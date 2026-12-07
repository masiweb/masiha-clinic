/*M!999999\- enable the sandbox mode */ 

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_provider_settings` (
  `provider` varchar(20) NOT NULL,
  `model` varchar(100) NOT NULL,
  `api_key_encrypted` text DEFAULT NULL,
  `enabled` tinyint(4) NOT NULL DEFAULT 0,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`provider`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_use_limits` (
  `staff_id` bigint(20) NOT NULL,
  `window_start` int(10) unsigned NOT NULL,
  `attempts` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`staff_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `audit` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `actor` bigint(20) NOT NULL,
  `action` varchar(80) NOT NULL,
  `entity` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `billing_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `entity_type` varchar(30) NOT NULL,
  `entity_id` bigint(20) unsigned NOT NULL,
  `action` varchar(40) NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `reason` varchar(1000) NOT NULL,
  `details` longtext NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `entity_type` (`entity_type`,`entity_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_appointment_identity` (
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `appointment_code` varchar(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `session_id` bigint(20) unsigned NOT NULL,
  `source_date` date NOT NULL,
  PRIMARY KEY (`account_key`,`appointment_code`),
  UNIQUE KEY `session_id` (`session_id`),
  KEY `record_id` (`record_id`),
  CONSTRAINT `boghrat_appointment_identity_ibfk_1` FOREIGN KEY (`record_id`) REFERENCES `import_records` (`id`),
  CONSTRAINT `boghrat_appointment_identity_ibfk_2` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_document_occurrences` (
  `record_id` bigint(20) unsigned NOT NULL,
  `occurrence_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `document_id` bigint(20) unsigned NOT NULL,
  `session_id` bigint(20) unsigned DEFAULT NULL,
  `source_date` date NOT NULL,
  `original_name` varchar(255) NOT NULL,
  PRIMARY KEY (`record_id`,`occurrence_key`),
  KEY `document_id` (`document_id`),
  KEY `session_id` (`session_id`),
  CONSTRAINT `boghrat_document_occurrences_ibfk_1` FOREIGN KEY (`record_id`) REFERENCES `import_records` (`id`),
  CONSTRAINT `boghrat_document_occurrences_ibfk_2` FOREIGN KEY (`document_id`) REFERENCES `physio_patient_documents` (`id`) ON DELETE CASCADE,
  CONSTRAINT `boghrat_document_occurrences_ibfk_3` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_native_payments` (
  `record_id` bigint(20) unsigned NOT NULL,
  `transaction_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `payment_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`record_id`,`transaction_key`),
  UNIQUE KEY `payment_id` (`payment_id`),
  CONSTRAINT `boghrat_native_payments_ibfk_1` FOREIGN KEY (`record_id`) REFERENCES `import_records` (`id`),
  CONSTRAINT `boghrat_native_payments_ibfk_2` FOREIGN KEY (`payment_id`) REFERENCES `physio_payments` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_patient_source_ids` (
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `boghrat_patient_id` varchar(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `pid` bigint(20) NOT NULL,
  `first_seen_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `last_seen_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`account_key`,`boghrat_patient_id`),
  UNIQUE KEY `account_key` (`account_key`,`record_id`),
  UNIQUE KEY `account_key_2` (`account_key`,`pid`),
  KEY `record_id` (`record_id`),
  CONSTRAINT `boghrat_patient_source_ids_ibfk_1` FOREIGN KEY (`record_id`) REFERENCES `import_records` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_source_id_live_runs` (
  `run_id` bigint(20) unsigned NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`run_id`),
  CONSTRAINT `boghrat_source_id_live_runs_ibfk_1` FOREIGN KEY (`run_id`) REFERENCES `boghrat_source_id_runs` (`run_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_source_id_live_targets` (
  `run_id` bigint(20) unsigned NOT NULL,
  `ordinal` int(10) unsigned NOT NULL,
  `page_no` int(10) unsigned NOT NULL,
  `row_no` int(10) unsigned NOT NULL,
  PRIMARY KEY (`run_id`,`ordinal`),
  CONSTRAINT `boghrat_source_id_live_targets_ibfk_1` FOREIGN KEY (`run_id`, `ordinal`) REFERENCES `boghrat_source_id_targets` (`run_id`, `ordinal`),
  CONSTRAINT `boghrat_source_id_live_targets_ibfk_2` FOREIGN KEY (`run_id`) REFERENCES `boghrat_source_id_live_runs` (`run_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_source_id_runs` (
  `run_id` bigint(20) unsigned NOT NULL,
  `target_count` int(10) unsigned NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`run_id`),
  CONSTRAINT `boghrat_source_id_runs_ibfk_1` FOREIGN KEY (`run_id`) REFERENCES `import_runs` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_source_id_targets` (
  `run_id` bigint(20) unsigned NOT NULL,
  `ordinal` int(10) unsigned NOT NULL,
  `source_id` varchar(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `row_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `profile_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  PRIMARY KEY (`run_id`,`ordinal`),
  UNIQUE KEY `run_id` (`run_id`,`source_id`),
  UNIQUE KEY `run_id_2` (`run_id`,`source_key`),
  CONSTRAINT `boghrat_source_id_targets_ibfk_1` FOREIGN KEY (`run_id`) REFERENCES `boghrat_source_id_runs` (`run_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_timeline_clinics` (
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `clinic_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`account_key`),
  KEY `clinic_id` (`clinic_id`),
  CONSTRAINT `boghrat_timeline_clinics_ibfk_1` FOREIGN KEY (`clinic_id`) REFERENCES `clinics` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `boghrat_timeline_patients` (
  `record_id` bigint(20) unsigned NOT NULL,
  `pid` bigint(20) NOT NULL,
  `items_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `finance_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `imported_at` timestamp NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`record_id`),
  CONSTRAINT `boghrat_timeline_patients_ibfk_1` FOREIGN KEY (`record_id`) REFERENCES `import_records` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinic_form_submission_values` (
  `submission_id` bigint(20) unsigned NOT NULL,
  `field_id` bigint(20) unsigned NOT NULL,
  `value_text` text NOT NULL DEFAULT '',
  PRIMARY KEY (`submission_id`,`field_id`),
  KEY `field_id` (`field_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinic_form_submissions` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `template_id` bigint(20) unsigned NOT NULL,
  `pid` bigint(20) NOT NULL,
  `source_system` varchar(40) NOT NULL DEFAULT 'masiha',
  `source_record_id` bigint(20) unsigned DEFAULT NULL,
  `source_submitted_jalali` varchar(20) NOT NULL DEFAULT '',
  `source_submitted_date` date DEFAULT NULL,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_system` (`source_system`,`source_record_id`,`template_id`),
  KEY `pid` (`pid`),
  KEY `template_id` (`template_id`),
  KEY `source_submitted_date` (`source_submitted_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinic_form_template_fields` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `template_id` bigint(20) unsigned NOT NULL,
  `field_key` char(64) NOT NULL,
  `label` varchar(160) NOT NULL,
  `field_type` varchar(30) NOT NULL DEFAULT 'text',
  `sort_order` int(11) NOT NULL DEFAULT 0,
  `required` tinyint(4) NOT NULL DEFAULT 0,
  `source_field_name` varchar(160) NOT NULL DEFAULT '',
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `template_id` (`template_id`,`field_key`),
  KEY `template_id_2` (`template_id`),
  KEY `sort_order` (`sort_order`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinic_form_templates` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `title` varchar(160) NOT NULL,
  `kind` varchar(20) NOT NULL DEFAULT 'general',
  `source_system` varchar(40) NOT NULL DEFAULT 'masiha',
  `source_name` varchar(160) NOT NULL DEFAULT '',
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_system` (`source_system`,`source_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinic_forms` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pid` bigint(20) NOT NULL,
  `title` varchar(160) NOT NULL,
  `kind` enum('visit','general') NOT NULL,
  `body` text NOT NULL,
  `created_by` bigint(20) NOT NULL,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `clinics` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `address` text NOT NULL,
  `phone` varchar(30) NOT NULL DEFAULT '',
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `custom_fonts` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `filename` varchar(80) NOT NULL,
  `format` varchar(10) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `diagnoses` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `discount_categories` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `kind` varchar(10) NOT NULL,
  `value` bigint(20) unsigned NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `document_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint(20) unsigned NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `old_type` bigint(20) unsigned DEFAULT NULL,
  `new_type` bigint(20) unsigned DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `document_id` (`document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `document_types` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `episode_billing` (
  `episode_id` bigint(20) unsigned NOT NULL,
  `mode` varchar(20) NOT NULL,
  `base_toman` bigint(20) unsigned NOT NULL,
  `discount_id` bigint(20) unsigned DEFAULT NULL,
  `discount_name` varchar(160) NOT NULL DEFAULT '',
  `discount_kind` varchar(10) NOT NULL DEFAULT 'fixed',
  `discount_value` bigint(20) unsigned NOT NULL DEFAULT 0,
  `discount_toman` bigint(20) unsigned NOT NULL DEFAULT 0,
  `net_toman` bigint(20) unsigned NOT NULL,
  `package_id` bigint(20) unsigned DEFAULT NULL,
  `package_snapshot` longtext DEFAULT NULL,
  `version` int(10) unsigned NOT NULL DEFAULT 1,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`episode_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `financial_changes` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `payment_id` bigint(20) unsigned NOT NULL,
  `old_amount` bigint(20) NOT NULL,
  `new_amount` bigint(20) NOT NULL,
  `reason` varchar(255) NOT NULL,
  `actor` bigint(20) NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `hashtags` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `color` varchar(7) NOT NULL DEFAULT '#0f766e',
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_checkpoints` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `run_id` bigint(20) unsigned NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `page_no` int(10) unsigned NOT NULL,
  `row_no` int(10) unsigned NOT NULL,
  `status` enum('pending','incomplete','complete') NOT NULL DEFAULT 'pending',
  `counted` tinyint(4) NOT NULL DEFAULT 0,
  `revisited` tinyint(4) NOT NULL DEFAULT 0,
  `error_code` varchar(80) NOT NULL DEFAULT '',
  PRIMARY KEY (`id`),
  UNIQUE KEY `run_id` (`run_id`,`source_key`),
  KEY `run_id_2` (`run_id`,`status`,`revisited`,`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_connections` (
  `id` int(11) NOT NULL,
  `login_url` varchar(255) NOT NULL DEFAULT 'https://account.boghrat.com/auth/sso',
  `source_url` varchar(512) NOT NULL DEFAULT 'https://app.boghrat.com/clinic/secretary/reception/',
  `username` varchar(100) NOT NULL DEFAULT '',
  `password_cipher` text DEFAULT NULL,
  `hourly_limit` int(11) NOT NULL DEFAULT 2000,
  `delay_seconds` int(11) NOT NULL DEFAULT 1,
  `total_limit` int(11) NOT NULL DEFAULT 100,
  `storage_mb` int(11) NOT NULL DEFAULT 128,
  `clinic_name` varchar(160) NOT NULL DEFAULT '',
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_event_goods` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_goods_id` bigint(20) unsigned DEFAULT NULL,
  `inventory_item_id` bigint(20) unsigned DEFAULT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL,
  `item_no` int(11) NOT NULL,
  `goods_name` varchar(255) NOT NULL,
  `quantity` decimal(12,3) NOT NULL DEFAULT 1.000,
  `amount_toman` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`event_no`,`item_no`),
  KEY `record_id_2` (`record_id`),
  KEY `goods_name` (`goods_name`),
  KEY `idx_import_event_goods_source_goods` (`source_goods_id`),
  KEY `idx_import_event_goods_inventory_item` (`inventory_item_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_event_payments` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL,
  `payment_no` int(11) NOT NULL,
  `amount_toman` bigint(20) DEFAULT NULL,
  `method` varchar(160) NOT NULL DEFAULT '',
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`event_no`,`payment_no`),
  KEY `record_id_2` (`record_id`),
  KEY `method` (`method`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_event_services` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_service_id` bigint(20) unsigned DEFAULT NULL,
  `service_id` bigint(20) unsigned DEFAULT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL,
  `item_no` int(11) NOT NULL,
  `service_name` varchar(255) NOT NULL,
  `amount_toman` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`event_no`,`item_no`),
  KEY `record_id_2` (`record_id`),
  KEY `service_name` (`service_name`),
  KEY `idx_import_event_services_source_service` (`source_service_id`),
  KEY `idx_import_event_services_service` (`service_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `run_id` bigint(20) unsigned NOT NULL,
  `code` varchar(40) NOT NULL,
  `page_no` int(11) NOT NULL DEFAULT 0,
  `row_no` int(11) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `run_id` (`run_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_finance_reviews` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `case_ref` char(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `run_id` bigint(20) unsigned NOT NULL,
  `page_no` int(10) unsigned NOT NULL,
  `row_no` int(10) unsigned NOT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `pid` bigint(20) NOT NULL,
  `diagnostic` varchar(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `status` enum('pending','retry_requested','resolved') NOT NULL DEFAULT 'pending',
  `first_seen_at` datetime(6) NOT NULL,
  `last_failed_at` datetime(6) NOT NULL,
  `retry_requested_at` datetime(6) DEFAULT NULL,
  `retry_requested_by` bigint(20) unsigned DEFAULT NULL,
  `resolved_at` datetime(6) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `case_ref` (`case_ref`),
  UNIQUE KEY `source_case` (`account_key`,`source_key`),
  KEY `review_queue` (`account_key`,`status`,`page_no`,`row_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_financial_allocations` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `transaction_id` bigint(20) unsigned NOT NULL,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL,
  `appointment_code` varchar(40) NOT NULL DEFAULT '',
  `amount_toman` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `transaction_id` (`transaction_id`,`event_no`),
  KEY `transaction_id_2` (`transaction_id`),
  KEY `record_id` (`record_id`,`event_no`),
  KEY `appointment_code` (`appointment_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_financial_lines` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `line_no` int(11) NOT NULL DEFAULT 0,
  `line_text` varchar(1000) NOT NULL,
  `line_hash` char(64) NOT NULL,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`line_no`),
  KEY `record_id_2` (`record_id`),
  KEY `line_hash` (`line_hash`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_financial_summary` (
  `record_id` bigint(20) unsigned NOT NULL,
  `service_revenue_toman` bigint(20) DEFAULT NULL,
  `goods_revenue_toman` bigint(20) DEFAULT NULL,
  `payments_toman` bigint(20) DEFAULT NULL,
  `refunds_toman` bigint(20) DEFAULT NULL,
  `discounts_toman` bigint(20) DEFAULT NULL,
  `difference_toman` bigint(20) DEFAULT NULL,
  `outstanding_toman` bigint(20) DEFAULT NULL,
  `credit_balance_toman` bigint(20) DEFAULT NULL,
  `payload` text NOT NULL DEFAULT '',
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`record_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_financial_transactions` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL DEFAULT -1,
  `tx_no` int(11) NOT NULL DEFAULT 0,
  `tx_type` varchar(40) NOT NULL,
  `amount_toman` bigint(20) DEFAULT NULL,
  `method` varchar(160) NOT NULL DEFAULT '',
  `date_jalali` varchar(20) NOT NULL DEFAULT '',
  `tx_date` date DEFAULT NULL,
  `appointment_code` varchar(40) NOT NULL DEFAULT '',
  `description` varchar(500) NOT NULL DEFAULT '',
  `is_snapshot` tinyint(4) NOT NULL DEFAULT 0,
  `payload` text NOT NULL DEFAULT '',
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`event_no`,`tx_no`),
  KEY `record_id_2` (`record_id`),
  KEY `tx_type` (`tx_type`),
  KEY `method` (`method`),
  KEY `appointment_code` (`appointment_code`),
  KEY `idx_import_financial_transactions_tx_date` (`tx_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_identity_observations` (
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `page_no` int(10) unsigned NOT NULL,
  `row_no` int(10) unsigned NOT NULL,
  `row_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `contact_key` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `canonical_key` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `mobile_key` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `national_key` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `profile_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `mobile_observed` tinyint(4) NOT NULL DEFAULT 0,
  `parser_verified` tinyint(4) NOT NULL DEFAULT 0,
  `technical_code` varchar(32) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  PRIMARY KEY (`account_key`,`page_no`,`row_no`),
  KEY `source_lookup` (`account_key`,`source_key`),
  KEY `contact_lookup` (`account_key`,`contact_key`),
  KEY `canonical_lookup` (`account_key`,`canonical_key`),
  KEY `mobile_lookup` (`account_key`,`mobile_key`),
  KEY `national_lookup` (`account_key`,`national_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_identity_review_recheck_archive` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `revision` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `locations` longtext NOT NULL,
  `member_count` int(10) unsigned NOT NULL,
  `member_keys` longtext NOT NULL,
  `decision` enum('pending','separate','same') NOT NULL DEFAULT 'pending',
  `evidence` longtext NOT NULL,
  `decision_version` bigint(20) unsigned NOT NULL DEFAULT 0,
  `decided_by` bigint(20) unsigned DEFAULT NULL,
  `decided_at` datetime DEFAULT NULL,
  `applied_at` datetime DEFAULT NULL,
  `mobile_reassessed_at` datetime DEFAULT NULL,
  `mobile_reassessment_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `legacy_missing_national` tinyint(4) NOT NULL DEFAULT 0,
  `parser_artifact_at` datetime DEFAULT NULL,
  `parser_superseded_at` datetime DEFAULT NULL,
  `parser_superseded_run` bigint(20) unsigned DEFAULT NULL,
  `archived_for_recheck_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `account_source` (`account_key`,`source_key`),
  KEY `account_applied` (`account_key`,`applied_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_identity_reviews` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `account_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `source_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `revision` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `locations` longtext NOT NULL,
  `member_count` int(10) unsigned NOT NULL,
  `member_keys` longtext NOT NULL,
  `decision` enum('pending','separate','same') NOT NULL DEFAULT 'pending',
  `evidence` longtext NOT NULL,
  `decision_version` bigint(20) unsigned NOT NULL DEFAULT 0,
  `decided_by` bigint(20) unsigned DEFAULT NULL,
  `decided_at` datetime DEFAULT NULL,
  `applied_at` datetime DEFAULT NULL,
  `mobile_reassessed_at` datetime DEFAULT NULL,
  `mobile_reassessment_hash` char(64) CHARACTER SET ascii COLLATE ascii_bin DEFAULT NULL,
  `legacy_missing_national` tinyint(4) NOT NULL DEFAULT 0,
  `parser_artifact_at` datetime DEFAULT NULL,
  `parser_superseded_at` datetime DEFAULT NULL,
  `parser_superseded_run` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `account_source` (`account_key`,`source_key`),
  KEY `account_applied` (`account_key`,`applied_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_media` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `source_key` char(64) NOT NULL,
  `source_scope` varchar(20) NOT NULL,
  `event_no` int(11) DEFAULT NULL,
  `appointment_code` varchar(40) NOT NULL DEFAULT '',
  `source_date_jalali` varchar(20) NOT NULL DEFAULT '',
  `source_identity_hash` char(64) NOT NULL DEFAULT '',
  `original_name` varchar(255) NOT NULL DEFAULT '',
  `mime` varchar(60) NOT NULL,
  `bytes` int(10) unsigned NOT NULL,
  `content_sha256` char(64) NOT NULL,
  `storage_name` varchar(96) NOT NULL,
  `document_id` bigint(20) unsigned DEFAULT NULL,
  `status` varchar(20) NOT NULL DEFAULT 'stored',
  `error_code` varchar(80) NOT NULL DEFAULT '',
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_import_media_source` (`record_id`,`source_key`),
  KEY `idx_import_media_record_scope` (`record_id`,`source_scope`,`event_no`),
  KEY `idx_import_media_content` (`record_id`,`content_sha256`),
  KEY `idx_import_media_document` (`document_id`),
  KEY `idx_import_media_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_media_scans` (
  `record_id` bigint(20) unsigned NOT NULL,
  `scope_key` varchar(80) NOT NULL,
  `source_scope` varchar(20) NOT NULL,
  `event_no` int(11) DEFAULT NULL,
  `expected_count` int(10) unsigned NOT NULL DEFAULT 0,
  `found_count` int(10) unsigned NOT NULL DEFAULT 0,
  `saved_count` int(10) unsigned NOT NULL DEFAULT 0,
  `status` varchar(20) NOT NULL DEFAULT 'pending',
  `error_code` varchar(80) NOT NULL DEFAULT '',
  `updated_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`record_id`,`scope_key`),
  KEY `idx_import_media_scans_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_patient_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `event_no` int(11) NOT NULL DEFAULT 0,
  `appointment_code` varchar(40) NOT NULL DEFAULT '',
  `date_jalali` varchar(20) NOT NULL DEFAULT '',
  `event_date` date DEFAULT NULL,
  `time_text` varchar(20) NOT NULL DEFAULT '',
  `registered_at_jalali` varchar(40) NOT NULL DEFAULT '',
  `registered_at` datetime DEFAULT NULL,
  `registration_method` varchar(160) NOT NULL DEFAULT '',
  `registration_code` varchar(40) NOT NULL DEFAULT 'unknown',
  `practitioner` varchar(255) NOT NULL DEFAULT '',
  `source_practitioner_id` bigint(20) unsigned DEFAULT NULL,
  `therapist_id` bigint(20) unsigned DEFAULT NULL,
  `reason` varchar(255) NOT NULL DEFAULT '',
  `reason_code` varchar(40) NOT NULL DEFAULT 'other',
  `mode` varchar(120) NOT NULL DEFAULT '',
  `mode_code` varchar(40) NOT NULL DEFAULT 'unknown',
  `status` varchar(160) NOT NULL DEFAULT '',
  `status_code` varchar(40) NOT NULL DEFAULT 'unknown',
  `debt_text` varchar(255) NOT NULL DEFAULT '',
  `debt_toman` bigint(20) DEFAULT NULL,
  `credit_toman` bigint(20) DEFAULT NULL,
  `service_cost_toman` bigint(20) DEFAULT NULL,
  `charge_total_toman` bigint(20) DEFAULT NULL,
  `service_items_total_toman` bigint(20) DEFAULT NULL,
  `goods_cost_toman` bigint(20) DEFAULT NULL,
  `discounts_toman` bigint(20) DEFAULT NULL,
  `payments_toman` bigint(20) DEFAULT NULL,
  `settled_toman` bigint(20) DEFAULT NULL,
  `payment_methods` text NOT NULL DEFAULT '',
  `notes` text NOT NULL DEFAULT '',
  `services` text NOT NULL DEFAULT '',
  `goods` text NOT NULL DEFAULT '',
  `payload` text NOT NULL,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`event_no`),
  KEY `appointment_code` (`appointment_code`),
  KEY `record_id_2` (`record_id`),
  KEY `idx_import_patient_events_event_date` (`event_date`),
  KEY `idx_import_patient_events_therapist` (`therapist_id`),
  KEY `idx_import_patient_events_status_code` (`status_code`),
  KEY `idx_import_patient_events_reason_code` (`reason_code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_patient_form_fields` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `form_no` int(11) NOT NULL DEFAULT 0,
  `field_no` int(11) NOT NULL DEFAULT 0,
  `form_name` varchar(160) NOT NULL DEFAULT '',
  `field_name` varchar(160) NOT NULL DEFAULT '',
  `field_value` text NOT NULL DEFAULT '',
  `field_type` varchar(30) NOT NULL DEFAULT 'text',
  `is_meta` tinyint(4) NOT NULL DEFAULT 0,
  `sort_order` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  UNIQUE KEY `record_id` (`record_id`,`form_no`,`field_no`),
  KEY `record_id_2` (`record_id`),
  KEY `form_name` (`form_name`),
  KEY `field_name` (`field_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_patient_profiles` (
  `record_id` bigint(20) unsigned NOT NULL,
  `full_name` varchar(255) NOT NULL DEFAULT '',
  `mobile` varchar(30) NOT NULL DEFAULT '',
  `phone_home` varchar(30) NOT NULL DEFAULT '',
  `national_id` varchar(20) NOT NULL DEFAULT '',
  `father_name` varchar(160) NOT NULL DEFAULT '',
  `marital_status` varchar(30) NOT NULL DEFAULT '',
  `birth_jalali` varchar(20) NOT NULL DEFAULT '',
  `referral_source` varchar(160) NOT NULL DEFAULT '',
  `source_registered_jalali` varchar(20) NOT NULL DEFAULT '',
  `clinic_registered_jalali` varchar(20) NOT NULL DEFAULT '',
  `address` text NOT NULL DEFAULT '',
  `medical_conditions` text NOT NULL DEFAULT '',
  `occupation` varchar(160) NOT NULL DEFAULT '',
  `education` varchar(160) NOT NULL DEFAULT '',
  `height_cm` smallint(5) unsigned DEFAULT NULL,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`record_id`),
  KEY `mobile` (`mobile`),
  KEY `national_id` (`national_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_quota` (
  `account_key` char(64) NOT NULL,
  `window_start` datetime NOT NULL,
  `attempts` int(11) NOT NULL DEFAULT 0,
  `next_at` datetime NOT NULL,
  PRIMARY KEY (`account_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_records` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `account_key` char(64) NOT NULL,
  `source_key` char(64) NOT NULL,
  `run_id` bigint(20) unsigned NOT NULL,
  `source_page` int(11) NOT NULL,
  `source_row` int(11) NOT NULL,
  `display_name` varchar(255) NOT NULL DEFAULT '',
  `national_id` varchar(20) NOT NULL DEFAULT '',
  `mobile` varchar(30) NOT NULL DEFAULT '',
  `confidence` varchar(20) NOT NULL DEFAULT 'review',
  `payload` mediumtext NOT NULL,
  `payload_hash` char(64) NOT NULL,
  `bytes` int(11) NOT NULL,
  `completeness` varchar(30) NOT NULL DEFAULT 'partial',
  `pid` bigint(20) DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `account_key` (`account_key`,`source_key`),
  KEY `run_id` (`run_id`),
  KEY `national_id` (`national_id`),
  KEY `mobile` (`mobile`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_runs` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `account_key` char(64) NOT NULL,
  `status` varchar(30) NOT NULL DEFAULT 'paused',
  `page_no` int(11) NOT NULL DEFAULT 1,
  `row_no` int(11) NOT NULL DEFAULT 0,
  `hourly_limit` int(11) NOT NULL,
  `delay_seconds` int(11) NOT NULL DEFAULT 1,
  `total_limit` int(11) NOT NULL,
  `storage_mb` int(11) NOT NULL,
  `processed` int(11) NOT NULL DEFAULT 0,
  `saved` int(11) NOT NULL DEFAULT 0,
  `duplicates` int(11) NOT NULL DEFAULT 0,
  `window_start` datetime DEFAULT NULL,
  `window_count` int(11) NOT NULL DEFAULT 0,
  `not_before` datetime DEFAULT NULL,
  `message` varchar(500) NOT NULL DEFAULT '',
  `created_by` bigint(20) NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_source_goods` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_name` varchar(255) NOT NULL,
  `normalized_key` char(64) NOT NULL,
  `first_seen` timestamp NULL DEFAULT current_timestamp(),
  `last_seen` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_name` (`source_name`),
  KEY `normalized_key` (`normalized_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_source_practitioner_map` (
  `source_practitioner_id` bigint(20) unsigned NOT NULL,
  `staff_id` bigint(20) unsigned NOT NULL,
  `mapping_mode` varchar(20) NOT NULL DEFAULT 'auto',
  `mapped_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`source_practitioner_id`),
  KEY `staff_id` (`staff_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_source_practitioners` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_name` varchar(255) NOT NULL,
  `normalized_key` char(64) NOT NULL,
  `first_seen` timestamp NULL DEFAULT current_timestamp(),
  `last_seen` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_name` (`source_name`),
  KEY `normalized_key` (`normalized_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_source_service_map` (
  `source_service_id` bigint(20) unsigned NOT NULL,
  `service_id` bigint(20) unsigned NOT NULL,
  `mapping_mode` varchar(20) NOT NULL DEFAULT 'auto',
  `mapped_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`source_service_id`),
  KEY `service_id` (`service_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_source_services` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_name` varchar(255) NOT NULL,
  `normalized_key` char(64) NOT NULL,
  `first_seen` timestamp NULL DEFAULT current_timestamp(),
  `last_seen` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_name` (`source_name`),
  KEY `normalized_key` (`normalized_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `import_versions` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `record_id` bigint(20) unsigned NOT NULL,
  `payload` mediumtext NOT NULL,
  `bytes` int(11) NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `record_id` (`record_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `inventory_items` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `unit` varchar(40) NOT NULL DEFAULT 'عدد',
  `sale_price_toman` bigint(20) unsigned NOT NULL DEFAULT 0,
  `opening_quantity` decimal(14,3) DEFAULT NULL,
  `opening_as_of` date DEFAULT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `source_good_id` bigint(20) unsigned DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`),
  UNIQUE KEY `source_good_id` (`source_good_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `inventory_movements` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `item_id` bigint(20) unsigned NOT NULL,
  `pid` bigint(20) DEFAULT NULL,
  `source_record_id` bigint(20) unsigned DEFAULT NULL,
  `event_no` int(11) DEFAULT NULL,
  `item_no` int(11) DEFAULT NULL,
  `appointment_code` varchar(40) NOT NULL DEFAULT '',
  `movement_type` varchar(40) NOT NULL,
  `quantity_delta` decimal(14,3) NOT NULL,
  `unit_price_toman` bigint(20) DEFAULT NULL,
  `total_toman` bigint(20) DEFAULT NULL,
  `occurred_on` date DEFAULT NULL,
  `affects_stock` tinyint(4) NOT NULL DEFAULT 1,
  `note` varchar(500) NOT NULL DEFAULT '',
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `session_id` bigint(20) unsigned DEFAULT NULL,
  `request_key` char(32) DEFAULT NULL,
  `reversal_of` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_record_id` (`source_record_id`,`event_no`,`item_no`,`movement_type`),
  UNIQUE KEY `idx_stock_request` (`request_key`),
  UNIQUE KEY `idx_stock_reversal` (`reversal_of`),
  KEY `item_id` (`item_id`),
  KEY `pid` (`pid`),
  KEY `occurred_on` (`occurred_on`),
  KEY `movement_type` (`movement_type`),
  KEY `idx_stock_session` (`session_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `labels` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `color` varchar(7) NOT NULL DEFAULT '#087f75',
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `is_default` tinyint(4) NOT NULL DEFAULT 0,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `login_limits` (
  `bucket` char(64) NOT NULL,
  `window_start` bigint(20) NOT NULL,
  `attempts` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`bucket`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `masiha_otp_challenges` (
  `id` char(64) NOT NULL,
  `pid` bigint(20) NOT NULL DEFAULT 0,
  `mobile_hash` char(64) NOT NULL,
  `code_hash` char(64) NOT NULL,
  `expires_at` bigint(20) NOT NULL,
  `attempts` int(11) NOT NULL DEFAULT 0,
  `consumed` tinyint(4) NOT NULL DEFAULT 0,
  `created_at` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `expires_at` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `masiha_otp_limits` (
  `bucket` char(64) NOT NULL,
  `window_start` bigint(20) NOT NULL,
  `attempts` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`bucket`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `package_items` (
  `package_id` bigint(20) unsigned NOT NULL,
  `service_id` bigint(20) unsigned NOT NULL,
  `quantity` int(10) unsigned NOT NULL DEFAULT 1,
  PRIMARY KEY (`package_id`,`service_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `packages` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `price` bigint(20) unsigned NOT NULL DEFAULT 0,
  `auto_price` tinyint(4) NOT NULL DEFAULT 1,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `patient_account_ledger` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pid` bigint(20) NOT NULL,
  `entry_date` date NOT NULL,
  `entry_type` varchar(40) NOT NULL,
  `debit_toman` bigint(20) NOT NULL DEFAULT 0,
  `credit_toman` bigint(20) NOT NULL DEFAULT 0,
  `reference` varchar(255) NOT NULL DEFAULT '',
  `source_system` varchar(40) NOT NULL DEFAULT 'masiha',
  `source_record_id` bigint(20) unsigned DEFAULT NULL,
  `entry_key` varchar(120) DEFAULT NULL,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `voided` tinyint(4) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `entry_key` (`entry_key`),
  KEY `pid` (`pid`),
  KEY `entry_date` (`entry_date`),
  KEY `entry_type` (`entry_type`),
  KEY `source_system` (`source_system`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `patient_label_modes` (
  `pid` bigint(20) NOT NULL,
  `selection_mode` enum('auto','manual') NOT NULL DEFAULT 'auto',
  PRIMARY KEY (`pid`),
  CONSTRAINT `fk_plm_patient` FOREIGN KEY (`pid`) REFERENCES `patients` (`pid`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `patient_profile_photos` (
  `pid` bigint(20) NOT NULL,
  `storage_name` varchar(96) NOT NULL,
  `mime` varchar(32) NOT NULL,
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`pid`),
  CONSTRAINT `fk_patient_profile_photos_pid` FOREIGN KEY (`pid`) REFERENCES `patients` (`pid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `patient_therapists` (
  `pid` bigint(20) NOT NULL,
  `therapist_id` bigint(20) unsigned NOT NULL,
  `service_id` bigint(20) unsigned NOT NULL DEFAULT 0,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`pid`,`therapist_id`,`service_id`),
  KEY `idx_patient_therapists_tid` (`therapist_id`),
  CONSTRAINT `fk_patient_therapists_patient` FOREIGN KEY (`pid`) REFERENCES `patients` (`pid`) ON DELETE CASCADE,
  CONSTRAINT `fk_patient_therapists_staff` FOREIGN KEY (`therapist_id`) REFERENCES `staff` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `patients` (
  `pid` bigint(20) NOT NULL AUTO_INCREMENT,
  `fname` varchar(80) NOT NULL,
  `lname` varchar(100) NOT NULL,
  `phone_cell` varchar(20) DEFAULT NULL,
  `phone_cell_secondary` varchar(20) DEFAULT NULL,
  `phone_home` varchar(30) NOT NULL DEFAULT '',
  `national_id` varchar(20) DEFAULT NULL,
  `father_name` varchar(160) NOT NULL DEFAULT '',
  `DOB` date DEFAULT NULL,
  `sex` varchar(20) NOT NULL DEFAULT '',
  `marital_status` varchar(30) NOT NULL DEFAULT '',
  `referral_source` varchar(160) NOT NULL DEFAULT '',
  `occupation` varchar(160) NOT NULL DEFAULT '',
  `education` varchar(160) NOT NULL DEFAULT '',
  `height_cm` smallint(5) unsigned DEFAULT NULL,
  `source_registered_date` date DEFAULT NULL,
  `clinic_registered_date` date DEFAULT NULL,
  `email` varchar(160) NOT NULL DEFAULT '',
  `address` text NOT NULL,
  `emergency_name` varchar(160) NOT NULL DEFAULT '',
  `emergency_phone` varchar(20) NOT NULL DEFAULT '',
  `notes` text NOT NULL,
  `medical_conditions` text NOT NULL DEFAULT '',
  `allow_patient_portal` varchar(3) NOT NULL DEFAULT 'NO',
  `providerID` bigint(20) NOT NULL DEFAULT 0,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `label_id` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`pid`),
  UNIQUE KEY `national_id` (`national_id`),
  KEY `lname` (`lname`,`fname`),
  KEY `idx_patients_phone_cell` (`phone_cell`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_audit` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `actor_id` bigint(20) NOT NULL,
  `action` varchar(60) NOT NULL,
  `entity_id` bigint(20) NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_episodes` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pid` bigint(20) NOT NULL,
  `diagnosis` varchar(255) NOT NULL,
  `body_region` varchar(100) NOT NULL,
  `referral` varchar(255) NOT NULL DEFAULT '',
  `assessment` text NOT NULL,
  `goals` text NOT NULL,
  `precautions` text NOT NULL,
  `exercises` text NOT NULL,
  `planned_sessions` smallint(5) unsigned NOT NULL,
  `fee_toman` bigint(20) unsigned NOT NULL DEFAULT 0,
  `status` enum('active','completed','cancelled') NOT NULL DEFAULT 'active',
  `created_by` bigint(20) NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `pid` (`pid`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`planned_sessions` between 1 and 365)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_patient_documents` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pid` bigint(20) NOT NULL,
  `title` varchar(150) NOT NULL,
  `storage_name` varchar(80) NOT NULL,
  `storage_area` varchar(24) NOT NULL DEFAULT 'documents',
  `mime` varchar(60) NOT NULL,
  `bytes` int(10) unsigned NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `document_type_id` bigint(20) unsigned DEFAULT NULL,
  `source_system` varchar(32) DEFAULT NULL,
  `source_record_id` bigint(20) unsigned DEFAULT NULL,
  `source_event_no` int(11) DEFAULT NULL,
  `source_date_jalali` varchar(20) DEFAULT NULL,
  `source_appointment_code` varchar(40) DEFAULT NULL,
  `content_sha256` char(64) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `storage_name` (`storage_name`),
  UNIQUE KEY `uq_patient_docs_content` (`pid`,`content_sha256`),
  KEY `pid` (`pid`),
  KEY `idx_patient_docs_source_event` (`pid`,`source_system`,`source_record_id`,`source_event_no`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_payments` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `episode_id` bigint(20) unsigned NOT NULL,
  `amount_toman` bigint(20) NOT NULL,
  `reference` varchar(100) NOT NULL DEFAULT '',
  `created_by` bigint(20) NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `voided` tinyint(4) NOT NULL DEFAULT 0,
  `change_reason` varchar(255) NOT NULL DEFAULT '',
  PRIMARY KEY (`id`),
  KEY `episode_id` (`episode_id`),
  CONSTRAINT `physio_payments_ibfk_1` FOREIGN KEY (`episode_id`) REFERENCES `physio_episodes` (`id`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`amount_toman` <> 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_session_documents` (
  `session_id` bigint(20) unsigned NOT NULL,
  `document_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`document_id`),
  KEY `document_id` (`document_id`),
  CONSTRAINT `physio_session_documents_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE,
  CONSTRAINT `physio_session_documents_ibfk_2` FOREIGN KEY (`document_id`) REFERENCES `physio_patient_documents` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_session_services` (
  `session_id` bigint(20) unsigned NOT NULL,
  `item_key` char(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `service_id` bigint(20) unsigned NOT NULL,
  `amount_toman` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`session_id`,`item_key`),
  CONSTRAINT `physio_session_services_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_sessions` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `episode_id` bigint(20) unsigned NOT NULL,
  `therapist_id` bigint(20) NOT NULL,
  `starts_at` datetime NOT NULL,
  `ends_at` datetime DEFAULT NULL,
  `room` varchar(100) NOT NULL,
  `equipment` varchar(100) NOT NULL DEFAULT '',
  `status` enum('scheduled','done','cancelled','absent') NOT NULL DEFAULT 'scheduled',
  `turn_state` varchar(20) NOT NULL DEFAULT 'none',
  `turn_updated_at` datetime DEFAULT NULL,
  `pain_before` tinyint(3) unsigned DEFAULT NULL,
  `pain_after` tinyint(3) unsigned DEFAULT NULL,
  `rom` varchar(255) NOT NULL DEFAULT '',
  `treatment` text NOT NULL,
  `notes` text NOT NULL,
  `created_by` bigint(20) NOT NULL,
  `created_at` timestamp NOT NULL DEFAULT current_timestamp(),
  `label_id` bigint(20) unsigned DEFAULT NULL,
  `clinic_id` bigint(20) unsigned NOT NULL DEFAULT 1,
  `service_id` bigint(20) unsigned DEFAULT NULL,
  `tariff_id` bigint(20) unsigned DEFAULT NULL,
  `tariff_title_snapshot` varchar(160) NOT NULL DEFAULT '',
  `price_snapshot` bigint(20) unsigned NOT NULL DEFAULT 0,
  `share_snapshot` decimal(14,2) NOT NULL DEFAULT 0.00,
  `visit_type_id` bigint(20) unsigned DEFAULT NULL,
  `package_id` bigint(20) unsigned DEFAULT NULL,
  `reception_notes` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `episode_id` (`episode_id`),
  KEY `starts_at` (`starts_at`,`ends_at`),
  KEY `idx_physio_sessions_turn_state` (`turn_state`),
  KEY `idx_physio_sessions_tariff` (`tariff_id`),
  CONSTRAINT `physio_sessions_ibfk_1` FOREIGN KEY (`episode_id`) REFERENCES `physio_episodes` (`id`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`ends_at` > `starts_at`),
  CONSTRAINT `CONSTRAINT_2` CHECK (`pain_before` between 0 and 10),
  CONSTRAINT `CONSTRAINT_3` CHECK (`pain_after` between 0 and 10)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `physio_slots` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `therapist_id` bigint(20) NOT NULL,
  `starts_at` datetime NOT NULL,
  `ends_at` datetime NOT NULL,
  `room` varchar(100) NOT NULL,
  `equipment` varchar(100) NOT NULL DEFAULT '',
  `enabled` tinyint(4) NOT NULL DEFAULT 1,
  `created_by` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_slot` (`therapist_id`,`starts_at`),
  KEY `starts_at` (`starts_at`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`ends_at` > `starts_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `referral_fees` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `episode_id` bigint(20) unsigned NOT NULL,
  `recipient` varchar(160) NOT NULL,
  `kind` enum('fixed','percent') NOT NULL,
  `value` decimal(14,2) NOT NULL,
  `created_by` bigint(20) NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `resources` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `kind` enum('room','equipment') NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`,`kind`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_categories` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_staff` (
  `service_id` bigint(20) unsigned NOT NULL,
  `staff_id` bigint(20) unsigned NOT NULL,
  `share_type` enum('fixed','percent') NOT NULL DEFAULT 'percent',
  `share_value` decimal(14,2) NOT NULL DEFAULT 0.00,
  PRIMARY KEY (`service_id`,`staff_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `service_tariffs` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `service_id` bigint(20) unsigned NOT NULL,
  `tariff_type` varchar(20) NOT NULL DEFAULT 'normal',
  `title` varchar(160) NOT NULL DEFAULT '',
  `contract_name` varchar(160) NOT NULL DEFAULT '',
  `price_toman` bigint(20) unsigned NOT NULL DEFAULT 0,
  `effective_from` date NOT NULL,
  `effective_to` date DEFAULT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `source_system` varchar(40) NOT NULL DEFAULT 'masiha',
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `service_id` (`service_id`),
  KEY `tariff_type` (`tariff_type`),
  KEY `effective_from` (`effective_from`),
  KEY `effective_to` (`effective_to`),
  KEY `active` (`active`,`deleted`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `services` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `price` bigint(20) unsigned NOT NULL DEFAULT 0,
  `duration` int(10) unsigned NOT NULL DEFAULT 30,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `category_id` bigint(20) unsigned DEFAULT NULL,
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_diagnoses` (
  `session_id` bigint(20) unsigned NOT NULL,
  `diagnosis_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`diagnosis_id`),
  KEY `diagnosis_id` (`diagnosis_id`),
  CONSTRAINT `session_diagnoses_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`),
  CONSTRAINT `session_diagnoses_ibfk_2` FOREIGN KEY (`diagnosis_id`) REFERENCES `diagnoses` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_hashtags` (
  `session_id` bigint(20) unsigned NOT NULL,
  `hashtag_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`hashtag_id`),
  KEY `idx_session_hashtags_tag` (`hashtag_id`),
  CONSTRAINT `fk_session_hashtags_session` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`),
  CONSTRAINT `fk_session_hashtags_tag` FOREIGN KEY (`hashtag_id`) REFERENCES `hashtags` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_label_modes` (
  `session_id` bigint(20) unsigned NOT NULL,
  `selection_mode` enum('auto','manual') NOT NULL DEFAULT 'auto',
  `booking_source` enum('scheduled','walkin') NOT NULL DEFAULT 'scheduled',
  `explanation` varchar(255) NOT NULL DEFAULT '',
  PRIMARY KEY (`session_id`),
  CONSTRAINT `fk_slm_session` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_labels` (
  `session_id` bigint(20) unsigned NOT NULL,
  `label_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`label_id`),
  KEY `label_id` (`label_id`),
  CONSTRAINT `session_labels_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`),
  CONSTRAINT `session_labels_ibfk_2` FOREIGN KEY (`label_id`) REFERENCES `labels` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_packages` (
  `session_id` bigint(20) unsigned NOT NULL,
  `package_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`package_id`),
  KEY `package_id` (`package_id`),
  CONSTRAINT `session_packages_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`),
  CONSTRAINT `session_packages_ibfk_2` FOREIGN KEY (`package_id`) REFERENCES `packages` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_treatment_plans` (
  `session_id` bigint(20) unsigned NOT NULL,
  `plan_text` text NOT NULL,
  `updated_by` bigint(20) DEFAULT NULL,
  `updated_at` timestamp NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`session_id`),
  CONSTRAINT `fk_stplan_session` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `session_treatment_programs` (
  `session_id` bigint(20) unsigned NOT NULL,
  `program_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`session_id`,`program_id`),
  KEY `fk_stp_program` (`program_id`),
  CONSTRAINT `fk_stp_program` FOREIGN KEY (`program_id`) REFERENCES `treatment_programs` (`id`),
  CONSTRAINT `fk_stp_session` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `settings` (
  `key` varchar(80) NOT NULL,
  `value` text NOT NULL,
  PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sms_audience_previews` (
  `id` char(32) NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `title` varchar(160) NOT NULL,
  `message` text NOT NULL,
  `filters` text NOT NULL,
  `recipients` longtext NOT NULL,
  `expires_at` datetime NOT NULL,
  `campaign_id` bigint(20) unsigned DEFAULT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sms_campaigns` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `title` varchar(160) NOT NULL,
  `message` text NOT NULL,
  `audience` varchar(40) NOT NULL DEFAULT 'manual',
  `queued_count` int(10) unsigned NOT NULL DEFAULT 0,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sms_outbox` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `pid` bigint(20) DEFAULT NULL,
  `session_id` bigint(20) unsigned DEFAULT NULL,
  `event_key` varchar(50) NOT NULL,
  `mobile` varchar(20) NOT NULL,
  `message` text NOT NULL,
  `status` varchar(20) NOT NULL DEFAULT 'queued',
  `scheduled_at` datetime NOT NULL,
  `sent_at` datetime DEFAULT NULL,
  `attempts` int(10) unsigned NOT NULL DEFAULT 0,
  `provider_message_id` varchar(120) NOT NULL DEFAULT '',
  `last_error` varchar(500) NOT NULL DEFAULT '',
  `dedupe_key` char(64) NOT NULL,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `dedupe_key` (`dedupe_key`),
  KEY `status` (`status`,`scheduled_at`),
  KEY `pid` (`pid`),
  KEY `session_id` (`session_id`),
  KEY `event_key` (`event_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `sms_templates` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `event_key` varchar(50) NOT NULL,
  `title` varchar(160) NOT NULL,
  `enabled` tinyint(4) NOT NULL DEFAULT 0,
  `message_template` text NOT NULL,
  `send_offset_minutes` int(11) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `event_key` (`event_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `staff` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `username` varchar(80) NOT NULL,
  `name` varchar(160) NOT NULL,
  `password_hash` varchar(255) NOT NULL,
  `role` enum('admin','reception','therapist','finance') NOT NULL DEFAULT 'reception',
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `color` varchar(8) NOT NULL DEFAULT '#0b8b7f',
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `deleted` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  UNIQUE KEY `username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `staff_permissions` (
  `staff_id` bigint(20) unsigned NOT NULL,
  `permissions` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`permissions`)),
  PRIMARY KEY (`staff_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `stock_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `item_id` bigint(20) unsigned NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `action` varchar(40) NOT NULL,
  `details` longtext NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `item_id` (`item_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `therapist_absences` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `therapist_id` bigint(20) unsigned NOT NULL,
  `starts_at` datetime NOT NULL,
  `ends_at` datetime NOT NULL,
  `reason` varchar(500) NOT NULL DEFAULT '',
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `therapist_id` (`therapist_id`),
  KEY `starts_at` (`starts_at`),
  KEY `ends_at` (`ends_at`),
  KEY `active` (`active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `therapist_schedules` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `therapist_id` bigint(20) unsigned NOT NULL,
  `clinic_id` bigint(20) unsigned DEFAULT NULL,
  `weekday` tinyint(3) unsigned NOT NULL,
  `start_time` time NOT NULL,
  `end_time` time NOT NULL,
  `effective_from` date DEFAULT NULL,
  `effective_to` date DEFAULT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  `created_by` bigint(20) NOT NULL DEFAULT 0,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `therapist_id` (`therapist_id`),
  KEY `clinic_id` (`clinic_id`),
  KEY `weekday` (`weekday`),
  KEY `active` (`active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `treatment_programs` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `active` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `visit_events` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `session_id` bigint(20) unsigned NOT NULL,
  `version` int(10) unsigned NOT NULL,
  `event_type` varchar(40) NOT NULL,
  `from_state` varchar(20) DEFAULT NULL,
  `to_state` varchar(20) NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `source` varchar(20) NOT NULL,
  `occurred_at` datetime NOT NULL DEFAULT current_timestamp(),
  `details` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`details`)),
  PRIMARY KEY (`id`),
  UNIQUE KEY `session_id` (`session_id`,`version`),
  KEY `session_id_2` (`session_id`,`occurred_at`,`id`),
  CONSTRAINT `visit_events_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `visit_history_links` (
  `source_hash` char(64) NOT NULL,
  `pid` bigint(20) NOT NULL,
  `decision` varchar(20) NOT NULL,
  `session_id` bigint(20) unsigned DEFAULT NULL,
  `evidence_hash` char(64) NOT NULL,
  `version` int(10) unsigned NOT NULL DEFAULT 1,
  `reason` varchar(1000) NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `updated_at` timestamp NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`source_hash`),
  UNIQUE KEY `session_id` (`session_id`),
  KEY `pid` (`pid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `visit_history_reviews` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `source_hash` char(64) NOT NULL,
  `pid` bigint(20) NOT NULL,
  `version` int(10) unsigned NOT NULL,
  `actor_id` bigint(20) NOT NULL,
  `reason` varchar(1000) NOT NULL,
  `details` longtext NOT NULL,
  `created_at` timestamp NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `source_hash` (`source_hash`,`version`),
  KEY `pid` (`pid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `visit_types` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `name` varchar(160) NOT NULL,
  `active` tinyint(4) NOT NULL DEFAULT 1,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `visit_workflows` (
  `session_id` bigint(20) unsigned NOT NULL,
  `state` varchar(20) NOT NULL,
  `version` int(10) unsigned NOT NULL DEFAULT 0,
  `arrived_at` datetime DEFAULT NULL,
  `called_at` datetime DEFAULT NULL,
  `treatment_started_at` datetime DEFAULT NULL,
  `treatment_finished_at` datetime DEFAULT NULL,
  `departed_at` datetime DEFAULT NULL,
  `updated_at` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`session_id`),
  KEY `state` (`state`),
  KEY `arrived_at` (`arrived_at`),
  CONSTRAINT `visit_workflows_ibfk_1` FOREIGN KEY (`session_id`) REFERENCES `physio_sessions` (`id`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`state` in ('scheduled','referred','waiting','in_service','visited','discharged','absent','cancelled'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

