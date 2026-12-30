-- ==========================================================================
-- Place Smart — Smart Student Placement Selection System
-- MySQL 8 schema. Generated from the SQLAlchemy metadata; regenerate with:
--     flask --app run export-schema
-- ==========================================================================

CREATE DATABASE IF NOT EXISTS `place_smart`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `place_smart`;
SET NAMES utf8mb4;

CREATE TABLE departments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	degree_program VARCHAR(80) NOT NULL, 
	batch_year INTEGER, 
	intake_capacity INTEGER, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_departments PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_departments_code ON departments (code);

CREATE TABLE skills (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(80) NOT NULL, 
	category VARCHAR(60) NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_skills PRIMARY KEY (id)
);

CREATE INDEX ix_skills_category ON skills (category);
CREATE UNIQUE INDEX ix_skills_name ON skills (name);

CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email VARCHAR(190) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(32) NOT NULL, 
	is_active BOOL NOT NULL, 
	is_locked BOOL NOT NULL, 
	failed_login_attempts INTEGER NOT NULL, 
	locked_until DATETIME, 
	last_login_at DATETIME, 
	password_changed_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE INDEX ix_users_role ON users (`role`);

CREATE TABLE audit_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	actor_user_id INTEGER, 
	actor_email VARCHAR(190), 
	actor_role VARCHAR(20), 
	action VARCHAR(80) NOT NULL, 
	entity_type VARCHAR(60) NOT NULL, 
	entity_id INTEGER, 
	`before` JSON, 
	after JSON, 
	reason TEXT, 
	ip_address VARCHAR(45), 
	user_agent VARCHAR(255), 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (id), 
	CONSTRAINT fk_audit_logs_actor_user_id_users FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);
CREATE INDEX ix_audit_logs_actor_user_id ON audit_logs (actor_user_id);
CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);
CREATE INDEX ix_audit_logs_entity_id ON audit_logs (entity_id);
CREATE INDEX ix_audit_logs_entity_type ON audit_logs (entity_type);

CREATE TABLE company_drives (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	company_name VARCHAR(150) NOT NULL, 
	role_title VARCHAR(150) NOT NULL, 
	description TEXT, 
	job_location VARCHAR(150), 
	package_lpa NUMERIC(6, 2), 
	drive_date DATE, 
	application_deadline DATETIME, 
	status VARCHAR(32) NOT NULL, 
	min_cgpa NUMERIC(4, 2), 
	max_active_arrears INTEGER, 
	max_cleared_arrears INTEGER, 
	min_tenth_percentage NUMERIC(5, 2), 
	min_twelfth_percentage NUMERIC(5, 2), 
	min_skill_match_percentage NUMERIC(5, 2), 
	allowed_department_ids JSON, 
	require_verified_academics BOOL NOT NULL, 
	created_by_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_company_drives PRIMARY KEY (id), 
	CONSTRAINT fk_company_drives_created_by_id_users FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_company_drives_company_name ON company_drives (company_name);
CREATE INDEX ix_company_drives_status ON company_drives (status);

CREATE TABLE password_reset_tokens (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(128) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	used_at DATETIME, 
	requested_ip VARCHAR(45), 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_password_reset_tokens PRIMARY KEY (id), 
	CONSTRAINT fk_password_reset_tokens_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_password_reset_tokens_token_hash ON password_reset_tokens (token_hash);
CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id);

CREATE TABLE questions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	category VARCHAR(32) NOT NULL, 
	difficulty VARCHAR(32) NOT NULL, 
	question_text TEXT NOT NULL, 
	options JSON NOT NULL, 
	correct_index INTEGER NOT NULL, 
	marks NUMERIC(5, 2) NOT NULL, 
	explanation TEXT, 
	is_active BOOL NOT NULL, 
	created_by_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_questions PRIMARY KEY (id), 
	CONSTRAINT fk_questions_created_by_id_users FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_questions_category ON questions (category);
CREATE INDEX ix_questions_difficulty ON questions (difficulty);

CREATE TABLE score_weight_versions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	version_no INTEGER NOT NULL, 
	version_label VARCHAR(20) NOT NULL, 
	academic_weight NUMERIC(5, 2) NOT NULL, 
	test_weight NUMERIC(5, 2) NOT NULL, 
	resume_weight NUMERIC(5, 2) NOT NULL, 
	certificate_weight NUMERIC(5, 2) NOT NULL, 
	activity_weight NUMERIC(5, 2) NOT NULL, 
	skill_match_weight NUMERIC(5, 2) NOT NULL, 
	change_reason TEXT NOT NULL, 
	is_active BOOL NOT NULL, 
	published_by_id INTEGER, 
	published_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_score_weight_versions PRIMARY KEY (id), 
	CONSTRAINT ck_score_weight_versions_skill_match_weight_range CHECK (skill_match_weight >= 0 AND skill_match_weight <= 100), 
	CONSTRAINT uq_score_weight_versions_version_label UNIQUE (version_label), 
	CONSTRAINT fk_score_weight_versions_published_by_id_users FOREIGN KEY(published_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_score_weight_versions_is_active ON score_weight_versions (is_active);
CREATE UNIQUE INDEX ix_score_weight_versions_version_no ON score_weight_versions (version_no);

CREATE TABLE skill_aliases (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	skill_id INTEGER NOT NULL, 
	alias VARCHAR(80) NOT NULL, 
	normalized VARCHAR(80) NOT NULL, 
	CONSTRAINT pk_skill_aliases PRIMARY KEY (id), 
	CONSTRAINT fk_skill_aliases_skill_id_skills FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE, 
	CONSTRAINT uq_skill_aliases_alias UNIQUE (alias)
);

CREATE UNIQUE INDEX ix_skill_aliases_normalized ON skill_aliases (normalized);
CREATE INDEX ix_skill_aliases_skill_id ON skill_aliases (skill_id);

CREATE TABLE students (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	register_number VARCHAR(30) NOT NULL, 
	full_name VARCHAR(150) NOT NULL, 
	department_id INTEGER NOT NULL, 
	batch_year INTEGER NOT NULL, 
	phone VARCHAR(20), 
	linkedin_url VARCHAR(255), 
	date_of_birth DATE, 
	profile_completion INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_students PRIMARY KEY (id), 
	CONSTRAINT fk_students_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	CONSTRAINT fk_students_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id) ON DELETE RESTRICT
);

CREATE INDEX ix_students_batch_year ON students (batch_year);
CREATE INDEX ix_students_department_id ON students (department_id);
CREATE UNIQUE INDEX ix_students_register_number ON students (register_number);
CREATE UNIQUE INDEX ix_students_user_id ON students (user_id);

CREATE TABLE tests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	title VARCHAR(150) NOT NULL, 
	description TEXT, 
	duration_minutes INTEGER NOT NULL, 
	start_at DATETIME, 
	end_at DATETIME, 
	is_published BOOL NOT NULL, 
	shuffle_questions BOOL NOT NULL, 
	shuffle_options BOOL NOT NULL, 
	max_attempts INTEGER NOT NULL, 
	pass_percentage NUMERIC(5, 2) NOT NULL, 
	weight_aptitude NUMERIC(5, 2) NOT NULL, 
	weight_logical NUMERIC(5, 2) NOT NULL, 
	weight_communication NUMERIC(5, 2) NOT NULL, 
	weight_programming NUMERIC(5, 2) NOT NULL, 
	weight_technical NUMERIC(5, 2) NOT NULL, 
	target_department_ids JSON, 
	created_by_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_tests PRIMARY KEY (id), 
	CONSTRAINT fk_tests_created_by_id_users FOREIGN KEY(created_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_tests_is_published ON tests (is_published);

CREATE TABLE drive_applications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	drive_id INTEGER NOT NULL, 
	student_id INTEGER NOT NULL, 
	eligibility_status VARCHAR(32) NOT NULL, 
	rule_results JSON, 
	eligibility_checked_at DATETIME NOT NULL, 
	overall_score_at_apply NUMERIC(6, 2), 
	skill_match_at_apply NUMERIC(5, 2), 
	match_score_at_apply NUMERIC(6, 2), 
	status VARCHAR(32) NOT NULL, 
	rank_in_drive INTEGER, 
	is_overridden BOOL NOT NULL, 
	override_reason TEXT, 
	decision_remark TEXT, 
	decided_by_id INTEGER, 
	decided_at DATETIME, 
	notified_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_drive_applications PRIMARY KEY (id), 
	CONSTRAINT uq_drive_student_application UNIQUE (drive_id, student_id), 
	CONSTRAINT fk_drive_applications_drive_id_company_drives FOREIGN KEY(drive_id) REFERENCES company_drives (id) ON DELETE CASCADE, 
	CONSTRAINT fk_drive_applications_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_drive_applications_decided_by_id_users FOREIGN KEY(decided_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_drive_applications_drive_id ON drive_applications (drive_id);
CREATE INDEX ix_drive_applications_eligibility_status ON drive_applications (eligibility_status);
CREATE INDEX ix_drive_applications_status ON drive_applications (status);
CREATE INDEX ix_drive_applications_student_id ON drive_applications (student_id);

CREATE TABLE drive_skills (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	drive_id INTEGER NOT NULL, 
	skill_id INTEGER NOT NULL, 
	is_mandatory BOOL NOT NULL, 
	CONSTRAINT pk_drive_skills PRIMARY KEY (id), 
	CONSTRAINT uq_drive_skill UNIQUE (drive_id, skill_id), 
	CONSTRAINT fk_drive_skills_drive_id_company_drives FOREIGN KEY(drive_id) REFERENCES company_drives (id) ON DELETE CASCADE, 
	CONSTRAINT fk_drive_skills_skill_id_skills FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE
);

CREATE INDEX ix_drive_skills_drive_id ON drive_skills (drive_id);
CREATE INDEX ix_drive_skills_skill_id ON drive_skills (skill_id);

CREATE TABLE semester_marks (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	semester_no INTEGER NOT NULL, 
	sgpa NUMERIC(4, 2), 
	active_arrears INTEGER NOT NULL, 
	verification_status VARCHAR(32) NOT NULL, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	remark TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_semester_marks PRIMARY KEY (id), 
	CONSTRAINT uq_semester_student_no UNIQUE (student_id, semester_no), 
	CONSTRAINT ck_semester_marks_semester_no_range CHECK (semester_no >= 1 AND semester_no <= 8), 
	CONSTRAINT fk_semester_marks_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_semester_marks_reviewed_by_id_users FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_semester_marks_student_id ON semester_marks (student_id);

CREATE TABLE student_scores (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	weight_version_id INTEGER NOT NULL, 
	academic_score NUMERIC(6, 2) NOT NULL, 
	test_score NUMERIC(6, 2) NOT NULL, 
	resume_score NUMERIC(6, 2) NOT NULL, 
	certificate_score NUMERIC(6, 2) NOT NULL, 
	activity_score NUMERIC(6, 2) NOT NULL, 
	overall_score NUMERIC(6, 2) NOT NULL, 
	breakdown JSON, 
	computed_at DATETIME NOT NULL, 
	is_current BOOL NOT NULL, 
	CONSTRAINT pk_student_scores PRIMARY KEY (id), 
	CONSTRAINT uq_score_student_version UNIQUE (student_id, weight_version_id), 
	CONSTRAINT fk_student_scores_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_student_scores_weight_version_id_score_weight_versions FOREIGN KEY(weight_version_id) REFERENCES score_weight_versions (id) ON DELETE RESTRICT
);

CREATE INDEX ix_student_scores_is_current ON student_scores (is_current);
CREATE INDEX ix_student_scores_student_id ON student_scores (student_id);
CREATE INDEX ix_student_scores_weight_version_id ON student_scores (weight_version_id);

CREATE TABLE test_attempts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	test_id INTEGER NOT NULL, 
	student_id INTEGER NOT NULL, 
	attempt_no INTEGER NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	started_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	submitted_at DATETIME, 
	last_autosave_at DATETIME, 
	question_order JSON, 
	total_score NUMERIC(6, 2), 
	max_score NUMERIC(6, 2), 
	percentage NUMERIC(5, 2), 
	section_scores JSON, 
	is_passed BOOL, 
	ip_address VARCHAR(45), 
	user_agent VARCHAR(255), 
	CONSTRAINT pk_test_attempts PRIMARY KEY (id), 
	CONSTRAINT uq_attempt_unique UNIQUE (test_id, student_id, attempt_no), 
	CONSTRAINT fk_test_attempts_test_id_tests FOREIGN KEY(test_id) REFERENCES tests (id) ON DELETE CASCADE, 
	CONSTRAINT fk_test_attempts_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE
);

CREATE INDEX ix_test_attempts_status ON test_attempts (status);
CREATE INDEX ix_test_attempts_student_id ON test_attempts (student_id);
CREATE INDEX ix_test_attempts_test_id ON test_attempts (test_id);

CREATE TABLE test_questions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	test_id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	order_index INTEGER NOT NULL, 
	marks_override NUMERIC(5, 2), 
	CONSTRAINT pk_test_questions PRIMARY KEY (id), 
	CONSTRAINT uq_test_question UNIQUE (test_id, question_id), 
	CONSTRAINT fk_test_questions_test_id_tests FOREIGN KEY(test_id) REFERENCES tests (id) ON DELETE CASCADE, 
	CONSTRAINT fk_test_questions_question_id_questions FOREIGN KEY(question_id) REFERENCES questions (id) ON DELETE CASCADE
);

CREATE INDEX ix_test_questions_question_id ON test_questions (question_id);
CREATE INDEX ix_test_questions_test_id ON test_questions (test_id);

CREATE TABLE uploaded_files (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER, 
	uploaded_by_id INTEGER, 
	kind VARCHAR(32) NOT NULL, 
	original_name VARCHAR(255) NOT NULL, 
	stored_name VARCHAR(120) NOT NULL, 
	relative_path VARCHAR(255) NOT NULL, 
	extension VARCHAR(10) NOT NULL, 
	mime_type VARCHAR(120), 
	size_bytes BIGINT NOT NULL, 
	checksum_sha256 VARCHAR(64), 
	is_deleted BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_uploaded_files PRIMARY KEY (id), 
	CONSTRAINT fk_uploaded_files_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_uploaded_files_uploaded_by_id_users FOREIGN KEY(uploaded_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	CONSTRAINT uq_uploaded_files_stored_name UNIQUE (stored_name)
);

CREATE INDEX ix_uploaded_files_checksum_sha256 ON uploaded_files (checksum_sha256);
CREATE INDEX ix_uploaded_files_kind ON uploaded_files (kind);
CREATE INDEX ix_uploaded_files_student_id ON uploaded_files (student_id);

CREATE TABLE academic_profiles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	cgpa NUMERIC(4, 2), 
	tenth_percentage NUMERIC(5, 2), 
	twelfth_percentage NUMERIC(5, 2), 
	active_arrears INTEGER NOT NULL, 
	cleared_arrears INTEGER NOT NULL, 
	semester_average_override NUMERIC(5, 2), 
	verification_status VARCHAR(32) NOT NULL, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	remark TEXT, 
	marksheet_file_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_academic_profiles PRIMARY KEY (id), 
	CONSTRAINT fk_academic_profiles_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_academic_profiles_reviewed_by_id_users FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL, 
	CONSTRAINT fk_academic_profiles_marksheet_file_id_uploaded_files FOREIGN KEY(marksheet_file_id) REFERENCES uploaded_files (id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX ix_academic_profiles_student_id ON academic_profiles (student_id);
CREATE INDEX ix_academic_profiles_verification_status ON academic_profiles (verification_status);

CREATE TABLE activities (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	file_id INTEGER, 
	activity_type VARCHAR(32) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	organization VARCHAR(150), 
	description TEXT, 
	event_date DATE, 
	is_winner BOOL NOT NULL, 
	award_position VARCHAR(60), 
	review_status VARCHAR(32) NOT NULL, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	remark TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_activities PRIMARY KEY (id), 
	CONSTRAINT fk_activities_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_activities_file_id_uploaded_files FOREIGN KEY(file_id) REFERENCES uploaded_files (id) ON DELETE SET NULL, 
	CONSTRAINT fk_activities_reviewed_by_id_users FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_activities_activity_type ON activities (activity_type);
CREATE INDEX ix_activities_review_status ON activities (review_status);
CREATE INDEX ix_activities_student_id ON activities (student_id);

CREATE TABLE certificates (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	file_id INTEGER, 
	cert_type VARCHAR(32) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	issuer VARCHAR(150), 
	issued_on DATE, 
	credential_id VARCHAR(120), 
	review_status VARCHAR(32) NOT NULL, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	remark TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_certificates PRIMARY KEY (id), 
	CONSTRAINT fk_certificates_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_certificates_file_id_uploaded_files FOREIGN KEY(file_id) REFERENCES uploaded_files (id) ON DELETE SET NULL, 
	CONSTRAINT fk_certificates_reviewed_by_id_users FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_certificates_cert_type ON certificates (cert_type);
CREATE INDEX ix_certificates_review_status ON certificates (review_status);
CREATE INDEX ix_certificates_student_id ON certificates (student_id);

CREATE TABLE resumes (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	student_id INTEGER NOT NULL, 
	file_id INTEGER, 
	version INTEGER NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	raw_text TEXT, 
	parsed_payload JSON, 
	skill_count INTEGER NOT NULL, 
	project_count INTEGER NOT NULL, 
	internship_count INTEGER NOT NULL, 
	experience_months INTEGER NOT NULL, 
	officer_remark TEXT, 
	reviewed_by_id INTEGER, 
	reviewed_at DATETIME, 
	confirmed_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_resumes PRIMARY KEY (id), 
	CONSTRAINT uq_resume_student_version UNIQUE (student_id, version), 
	CONSTRAINT fk_resumes_student_id_students FOREIGN KEY(student_id) REFERENCES students (id) ON DELETE CASCADE, 
	CONSTRAINT fk_resumes_file_id_uploaded_files FOREIGN KEY(file_id) REFERENCES uploaded_files (id) ON DELETE SET NULL, 
	CONSTRAINT fk_resumes_reviewed_by_id_users FOREIGN KEY(reviewed_by_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_resumes_status ON resumes (status);
CREATE INDEX ix_resumes_student_id ON resumes (student_id);

CREATE TABLE test_answers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	attempt_id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	selected_index INTEGER, 
	is_marked_for_review BOOL NOT NULL, 
	is_correct BOOL, 
	awarded_marks NUMERIC(5, 2) NOT NULL, 
	time_spent_seconds INTEGER NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_test_answers PRIMARY KEY (id), 
	CONSTRAINT uq_attempt_question_answer UNIQUE (attempt_id, question_id), 
	CONSTRAINT fk_test_answers_attempt_id_test_attempts FOREIGN KEY(attempt_id) REFERENCES test_attempts (id) ON DELETE CASCADE, 
	CONSTRAINT fk_test_answers_question_id_questions FOREIGN KEY(question_id) REFERENCES questions (id) ON DELETE CASCADE
);

CREATE INDEX ix_test_answers_attempt_id ON test_answers (attempt_id);
CREATE INDEX ix_test_answers_question_id ON test_answers (question_id);

CREATE TABLE resume_experiences (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	resume_id INTEGER NOT NULL, 
	organization VARCHAR(150) NOT NULL, 
	description TEXT, 
	months INTEGER NOT NULL, 
	CONSTRAINT pk_resume_experiences PRIMARY KEY (id), 
	CONSTRAINT fk_resume_experiences_resume_id_resumes FOREIGN KEY(resume_id) REFERENCES resumes (id) ON DELETE CASCADE
);

CREATE INDEX ix_resume_experiences_resume_id ON resume_experiences (resume_id);

CREATE TABLE resume_internships (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	resume_id INTEGER NOT NULL, 
	company VARCHAR(150) NOT NULL, 
	`role` VARCHAR(150), 
	months INTEGER NOT NULL, 
	description TEXT, 
	CONSTRAINT pk_resume_internships PRIMARY KEY (id), 
	CONSTRAINT fk_resume_internships_resume_id_resumes FOREIGN KEY(resume_id) REFERENCES resumes (id) ON DELETE CASCADE
);

CREATE INDEX ix_resume_internships_resume_id ON resume_internships (resume_id);

CREATE TABLE resume_projects (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	resume_id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	description TEXT, 
	tech_stack VARCHAR(255), 
	CONSTRAINT pk_resume_projects PRIMARY KEY (id), 
	CONSTRAINT fk_resume_projects_resume_id_resumes FOREIGN KEY(resume_id) REFERENCES resumes (id) ON DELETE CASCADE
);

CREATE INDEX ix_resume_projects_resume_id ON resume_projects (resume_id);

CREATE TABLE resume_skills (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	resume_id INTEGER NOT NULL, 
	skill_id INTEGER NOT NULL, 
	evidence VARCHAR(255), 
	confidence FLOAT NOT NULL, 
	added_by_student BOOL NOT NULL, 
	CONSTRAINT pk_resume_skills PRIMARY KEY (id), 
	CONSTRAINT uq_resume_skill UNIQUE (resume_id, skill_id), 
	CONSTRAINT fk_resume_skills_resume_id_resumes FOREIGN KEY(resume_id) REFERENCES resumes (id) ON DELETE CASCADE, 
	CONSTRAINT fk_resume_skills_skill_id_skills FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE
);

CREATE INDEX ix_resume_skills_resume_id ON resume_skills (resume_id);
CREATE INDEX ix_resume_skills_skill_id ON resume_skills (skill_id);

