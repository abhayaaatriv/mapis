-- ============================================================
-- Rural Road Mapping Platform - PostgreSQL + PostGIS Schema
-- ============================================================

-- Enable PostGIS extension
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ============================================================
-- USERS TABLE
-- ============================================================
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    username        VARCHAR(50) UNIQUE NOT NULL,
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    full_name       VARCHAR(100),
    phone           VARCHAR(15),
    preferred_lang  VARCHAR(10) DEFAULT 'en',   -- 'en' or 'hi'
    role            VARCHAR(20) DEFAULT 'contributor', -- contributor | admin | validator
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    last_login      TIMESTAMPTZ
);

CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_username ON users(username);

-- ============================================================
-- CONTRIBUTOR SCORES TABLE
-- ============================================================
CREATE TABLE contributor_scores (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id             UUID REFERENCES users(id) ON DELETE CASCADE,
    trust_score         FLOAT DEFAULT 50.0,          -- 0-100 scale
    total_submissions   INTEGER DEFAULT 0,
    accepted_roads      INTEGER DEFAULT 0,
    rejected_roads      INTEGER DEFAULT 0,
    total_km_mapped     FLOAT DEFAULT 0.0,
    badges              JSONB DEFAULT '[]',           -- array of badge objects
    rank                INTEGER,
    last_updated        TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(user_id)
);

CREATE INDEX idx_scores_trust ON contributor_scores(trust_score DESC);
CREATE INDEX idx_scores_user ON contributor_scores(user_id);

-- ============================================================
-- ROADS TABLE  (main spatial data)
-- ============================================================
CREATE TABLE roads (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name                VARCHAR(255),
    road_type           VARCHAR(50) DEFAULT 'rural',  -- rural | village | farm | track
    geometry            GEOMETRY(LINESTRING, 4326) NOT NULL,
    snapped_geometry    GEOMETRY(LINESTRING, 4326),    -- after SnapToRoad API
    length_meters       FLOAT,
    status              VARCHAR(20) DEFAULT 'pending', -- pending | verified | rejected | merged
    confidence_score    FLOAT DEFAULT 0.0,             -- 0-1 composite confidence
    ml_score            FLOAT,                         -- isolation forest anomaly score
    contributor_id      UUID REFERENCES users(id),
    admin_area          VARCHAR(255),                  -- district/block
    state               VARCHAR(100),
    metadata            JSONB DEFAULT '{}',            -- speed, timestamps, device info
    tags                JSONB DEFAULT '{}',            -- surface, width, condition
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    verified_at         TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

-- Spatial index for fast geospatial queries
CREATE INDEX idx_roads_geometry ON roads USING GIST(geometry);
CREATE INDEX idx_roads_snapped ON roads USING GIST(snapped_geometry);
CREATE INDEX idx_roads_status ON roads(status);
CREATE INDEX idx_roads_contributor ON roads(contributor_id);
CREATE INDEX idx_roads_created ON roads(created_at DESC);

-- ============================================================
-- CONTRIBUTIONS TABLE  (GPS trace submissions)
-- ============================================================
CREATE TABLE contributions (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id             UUID REFERENCES users(id) ON DELETE SET NULL,
    road_id             UUID REFERENCES roads(id) ON DELETE CASCADE,
    raw_gps_points      JSONB NOT NULL,               -- array of {lat, lng, timestamp, accuracy}
    device_info         JSONB DEFAULT '{}',            -- OS, device model, GPS accuracy
    upload_method       VARCHAR(20) DEFAULT 'draw',   -- draw | gpx | manual
    gpx_file_path       VARCHAR(500),
    submission_ip       INET,
    offline_created_at  TIMESTAMPTZ,                  -- when created offline
    synced_at           TIMESTAMPTZ DEFAULT NOW(),
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_contributions_user ON contributions(user_id);
CREATE INDEX idx_contributions_road ON contributions(road_id);

-- ============================================================
-- VALIDATIONS TABLE
-- ============================================================
CREATE TABLE validations (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    road_id                 UUID REFERENCES roads(id) ON DELETE CASCADE,
    validator_id            UUID REFERENCES users(id) ON DELETE SET NULL,  -- NULL = AI validator
    validation_type         VARCHAR(20) DEFAULT 'ai',  -- ai | human | consensus
    decision                VARCHAR(20),               -- accepted | rejected | needs_review
    confidence              FLOAT,                     -- 0-1
    
    -- AI validation details
    snap_to_road_applied    BOOLEAN DEFAULT FALSE,
    isolation_forest_score  FLOAT,
    rule_violations         JSONB DEFAULT '[]',        -- list of violated rules
    feature_vector          JSONB DEFAULT '{}',        -- extracted features
    
    -- Geometric analysis
    road_length_m           FLOAT,
    avg_speed_kmh           FLOAT,
    max_speed_kmh           FLOAT,
    curvature_index         FLOAT,
    point_density           FLOAT,
    overlap_with_existing   FLOAT,                     -- 0-1 overlap ratio
    
    notes                   TEXT,
    created_at              TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_validations_road ON validations(road_id);
CREATE INDEX idx_validations_type ON validations(validation_type);
CREATE INDEX idx_validations_decision ON validations(decision);

-- ============================================================
-- ROAD GRAPH TABLE (merged verified roads)
-- ============================================================
CREATE TABLE road_graph_nodes (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    location    GEOMETRY(POINT, 4326) NOT NULL,
    node_type   VARCHAR(20) DEFAULT 'intersection',
    metadata    JSONB DEFAULT '{}'
);

CREATE INDEX idx_nodes_location ON road_graph_nodes USING GIST(location);

CREATE TABLE road_graph_edges (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_node_id  UUID REFERENCES road_graph_nodes(id),
    target_node_id  UUID REFERENCES road_graph_nodes(id),
    road_id         UUID REFERENCES roads(id),
    geometry        GEOMETRY(LINESTRING, 4326),
    length_meters   FLOAT,
    traversal_time  FLOAT,  -- estimated seconds
    road_quality    FLOAT DEFAULT 0.5,
    is_bidirectional BOOLEAN DEFAULT TRUE,
    metadata        JSONB DEFAULT '{}'
);

CREATE INDEX idx_edges_source ON road_graph_edges(source_node_id);
CREATE INDEX idx_edges_target ON road_graph_edges(target_node_id);
CREATE INDEX idx_edges_geometry ON road_graph_edges USING GIST(geometry);

-- ============================================================
-- BADGES TABLE (gamification)
-- ============================================================
CREATE TABLE badges (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(50) UNIQUE NOT NULL,
    name        VARCHAR(100) NOT NULL,
    name_hi     VARCHAR(100),                          -- Hindi name
    description TEXT,
    icon        VARCHAR(10),                           -- emoji
    threshold   JSONB,                                 -- condition to earn
    points      INTEGER DEFAULT 10
);

INSERT INTO badges (code, name, name_hi, description, icon, threshold, points) VALUES
('first_road',     'Pathfinder',          'पथदर्शक',      'Submit your first road',           '🛤️',  '{"submissions": 1}',   10),
('ten_roads',      'Road Builder',        'सड़क निर्माता', 'Submit 10 verified roads',          '🏗️',  '{"accepted": 10}',     50),
('hundred_roads',  'Highway Hero',        'राजमार्ग वीर',  'Submit 100 verified roads',         '🦸',  '{"accepted": 100}',   200),
('trust_master',   'Trust Champion',      'विश्वास चैंपियन','Reach trust score of 90+',         '⭐',  '{"trust_score": 90}',  100),
('first_km',       'Kilometer Mapper',    'किलोमीटर मैपर', 'Map your first kilometer',          '📍',  '{"km_mapped": 1}',     15),
('hundred_km',     'Century Mapper',      'शताब्दी मैपर',  'Map 100+ kilometers of roads',     '🗺️',  '{"km_mapped": 100}',  300),
('validator',      'Quality Guardian',    'गुणवत्ता रक्षक','Have 95%+ acceptance rate (10+ subs)','🛡️','{"acceptance_rate": 0.95, "min_submissions": 10}', 150),
('streak_7',       'Week Warrior',        'सप्ताह योद्धा', 'Contribute 7 days in a row',        '🔥',  '{"streak_days": 7}',   75);

-- ============================================================
-- AUDIT LOG
-- ============================================================
CREATE TABLE audit_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     UUID REFERENCES users(id) ON DELETE SET NULL,
    action      VARCHAR(100) NOT NULL,
    entity_type VARCHAR(50),
    entity_id   UUID,
    details     JSONB DEFAULT '{}',
    ip_address  INET,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_audit_user ON audit_log(user_id);
CREATE INDEX idx_audit_action ON audit_log(action);
CREATE INDEX idx_audit_created ON audit_log(created_at DESC);

-- ============================================================
-- FUNCTIONS & TRIGGERS
-- ============================================================

-- Auto-update updated_at
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER roads_updated_at
    BEFORE UPDATE ON roads
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- Calculate road length when geometry changes
CREATE OR REPLACE FUNCTION calculate_road_length()
RETURNS TRIGGER AS $$
BEGIN
    NEW.length_meters = ST_Length(NEW.geometry::geography);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER roads_length
    BEFORE INSERT OR UPDATE OF geometry ON roads
    FOR EACH ROW EXECUTE FUNCTION calculate_road_length();

-- Initialize contributor score on user creation
CREATE OR REPLACE FUNCTION init_contributor_score()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO contributor_scores (user_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER user_score_init
    AFTER INSERT ON users
    FOR EACH ROW EXECUTE FUNCTION init_contributor_score();

-- ============================================================
-- VIEWS
-- ============================================================

CREATE VIEW verified_roads_view AS
SELECT 
    r.id, r.name, r.road_type, r.geometry, r.length_meters,
    r.confidence_score, r.admin_area, r.state, r.metadata, r.tags,
    r.created_at, r.verified_at,
    u.username as contributor_name,
    cs.trust_score as contributor_trust
FROM roads r
LEFT JOIN users u ON r.contributor_id = u.id
LEFT JOIN contributor_scores cs ON cs.user_id = r.contributor_id
WHERE r.status = 'verified';

CREATE VIEW leaderboard_view AS
SELECT 
    u.id, u.username, u.full_name,
    cs.trust_score, cs.total_submissions, cs.accepted_roads,
    cs.total_km_mapped, cs.badges,
    RANK() OVER (ORDER BY cs.trust_score DESC, cs.accepted_roads DESC) as rank
FROM users u
JOIN contributor_scores cs ON cs.user_id = u.id
WHERE u.role = 'contributor' AND u.is_active = TRUE;

-- Sample seed data
INSERT INTO users (id, username, email, password_hash, full_name, role) VALUES
    ('00000000-0000-0000-0000-000000000001', 'admin', 'admin@ruralroads.in', 
     '$2b$12$placeholder_hash', 'System Admin', 'admin');
