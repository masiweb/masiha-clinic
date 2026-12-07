-- Fresh-install reference rows only. No production records or connection credentials.

START TRANSACTION;

INSERT INTO import_connections(id,total_limit) VALUES(1,300);

INSERT INTO clinics(id,name,address) SELECT 1,COALESCE((SELECT value FROM settings WHERE `key`='name'),'مدیریت کلینیک مسیحا'),'' WHERE NOT EXISTS(SELECT 1 FROM clinics WHERE id=1);

INSERT INTO settings(`key`,value)
SELECT 'sms_notifications','0'
WHERE NOT EXISTS(SELECT 1 FROM settings WHERE `key`='sms_notifications');

INSERT INTO sms_templates(event_key,title,enabled,message_template,send_offset_minutes)
VALUES
 ('welcome','خوش‌آمدگویی',0,'{patient_name} عزیز، پرونده شما در {clinic_name} ثبت شد.',0),
 ('appointment_created','ثبت نوبت',0,'{first_name} {last_name} عزیز، نوبت شما در تاریخ {date} در کلینیک {clinic_name} با {doctor_name} ثبت شد.',0),
 ('appointment_reminder','یادآوری نوبت',0,'یادآوری {clinic_name}: نوبت شما {date} ساعت {time} با {therapist} است.',1440),
 ('absence','عدم مراجعه',0,'{patient_name} عزیز، عدم مراجعه شما برای نوبت {date} ساعت {time} در {clinic_name} ثبت شد.',0),
 ('birthday','تبریک تولد',0,'{patient_name} عزیز، تولدتان مبارک. با آرزوی سلامتی از طرف {clinic_name}.',0)
ON DUPLICATE KEY UPDATE title=VALUES(title);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'ویزیت','#6366F1',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='ویزیت' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'ویزیت درمان','#F97316',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='ویزیت درمان' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'بیمار جدید','#0EA5E9',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='بیمار جدید' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'نرمال','#10B981',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='نرمال' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'حضوری','#F59E0B',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='حضوری' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'ورزش درمانی','#8B5CF6',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='ورزش درمانی' AND deleted=0);

INSERT INTO labels(name,color,active,is_default,deleted)
SELECT 'تمرین پلاس','#EC4899',1,0,0 WHERE NOT EXISTS(SELECT 1 FROM labels WHERE name='تمرین پلاس' AND deleted=0);

INSERT INTO treatment_programs(name,active) VALUES('ورزش درمانی',1)
 ON DUPLICATE KEY UPDATE name=VALUES(name);

INSERT INTO treatment_programs(name,active) VALUES('تمرین پلاس',1)
 ON DUPLICATE KEY UPDATE name=VALUES(name);

INSERT INTO treatment_programs(name,active) VALUES('فیزیوتراپی و تمرین',1)
 ON DUPLICATE KEY UPDATE name=VALUES(name);

COMMIT;

