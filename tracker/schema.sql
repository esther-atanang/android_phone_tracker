DROP TABLE IF EXISTS account;
DROP TABLE IF EXISTS devices;
DROP TABLE IF EXISTS tracked_apps;

CREATE TABLE IF NOT EXISTS account (
    id  BLOB PRIMARY KEY,
    username TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL ,
    password TEXT NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT 0 CHECK (verified IN (0, 1)),
    setup INT NOT NULL DEFAULT 0 CHECK (verified <= 4 AND verified >= 0),
    done INT NOT NULL  DEFAULT 0 CHECK (verified <= 4 AND verified >= 0),
    work_start_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK(length(work_start_time) <= 19 AND datetime(work_start_time, '+0 days') IS work_start_time ),
    work_end_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK(length(work_end_time) <= 19 AND datetime(work_end_time, '+0 days') IS work_end_time ),
    workdays TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK(length(created_at) <= 19 AND datetime(created_at, '+0 days') IS created_at ),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK(length(updated_at) <= 19 AND datetime(updated_at, '+0 days') IS updated_at )
);


CREATE TABLE IF NOT EXISTS devices (
    id BLOB PRIMARY KEY,
    device_owner BLOB REFERENCES account(id),
    device_name TEXT NOT NULL,
    serial_number TEXT NOT NULL,
    manufacturer TEXT NOT NULL,
    model TEXT NOT NULL,
    device_type TEXT NOT NULL,
    android_version TEXT NOT NULL,
    sdk_version TEXT NOT NULL,
    build_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK(length(created_at) <= 19 AND datetime(created_at, '+0 days') IS created_at )
);

CREATE TABLE IF NOT EXISTS tracked_apps (
    id BLOB PRIMARY KEY,
    connected_user BLOB REFERENCES account(id),
    app_path TEXT NOT NULL,
    app_icon TEXT NOT NULL,
    app_name TEXT NOT NULL,
    CONSTRAINT uq_app_user UNIQUE (connected_user, app_path, app_icon, app_name)
)