DROP DATABASE IF EXISTS norwaydle_db;
CREATE DATABASE norwaydle_db;
USE norwaydle_db;

-- CREATE TABLE users (
-- 	user_id	INT AUTO_INCREMENT PRIMARY KEY,
-- 	username VARCHAR(30) NOT NULL UNIQUE,
-- 	email VARCHAR(255) NOT NULL,
-- 	password_hash VARCHAR(255) NOT NULL,
--     profile_pic VARCHAR(50) NOT NULL DEFAULT 'ProfileIcon',
-- 	is_admin BOOLEAN NOT NULL DEFAULT FALSE,
-- 	created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
-- );

CREATE TABLE daily_municipalities (
    daily_date DATE PRIMARY KEY,
    municipality CHAR(32),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) CHARACTER SET utf8mb4 COLLATE utf8mb4_da_0900_ai_ci;
    
    
CREATE TABLE daily_coordinates(
	id INT AUTO_INCREMENT PRIMARY KEY,
    daily_date DATE NOT NULL,
    coordinate POINT NOT NULL SRID 4326,
    CONSTRAINT fk_daily_date FOREIGN KEY (daily_date) REFERENCES daily_municipalities(daily_date) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_da_0900_ai_ci;