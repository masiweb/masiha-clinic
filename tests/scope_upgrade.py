"""Private MariaDB regression for the pre-patient-scope appointment schema."""
import subprocess


def verify(client, query, plan, dump):
    name = "legacy_scope"
    query(None, f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    migration = next(p for p in plan if p.name == "appointment-patient-scope.sql")

    def apply(path, check=True):
        return subprocess.run([*client, name], input=path.read_bytes(), check=check,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    for path in plan[:plan.index(migration)]:
        apply(path)
    query(name, """INSERT INTO patients(pid,fname,lname,address,notes)
        VALUES(81,'Synthetic','First','',''),(82,'Synthetic','Second','','');
        INSERT INTO physio_episodes(id,pid,diagnosis,body_region,assessment,goals,precautions,exercises,planned_sessions,created_by)
        VALUES(81,81,'','','','','','',1,1);
        INSERT INTO physio_sessions(id,episode_id,therapist_id,starts_at,ends_at,room,treatment,notes,created_by)
        VALUES(81,81,1,'2030-01-01 10:00','2030-01-01 10:30','','','',1);
        INSERT INTO physio_payments(episode_id,amount_toman,created_by) VALUES(81,75000,1);
        INSERT INTO import_records(id,account_key,source_key,run_id,source_page,source_row,payload,payload_hash,bytes,pid)
        VALUES(81,REPEAT('a',64),REPEAT('b',64),1,1,1,'{}',SHA2('{}',256),2,82);
        INSERT INTO boghrat_appointment_identity(account_key,appointment_code,record_id,session_id,source_date)
        VALUES(REPEAT('a',64),'SYNTH-01',81,81,'2030-01-01');""")
    before = subprocess.check_output([*dump, name])
    rejected = apply(migration, check=False)
    assert rejected.returncode and b"rejected inconsistent ownership" in rejected.stderr
    assert subprocess.check_output([*dump, name]) == before
    query(name, "UPDATE import_records SET pid=81 WHERE id=81")
    before = subprocess.check_output([*dump, name])
    for path in plan[plan.index(migration):]:
        apply(path)
    assert query(name, "SELECT CONCAT_WS(',',pid,appointment_code,record_id,session_id) "
                       "FROM boghrat_appointment_identity") == "81,SYNTH-01,81,81"
    assert query(name, "SELECT SUM(amount_toman) FROM physio_payments WHERE episode_id=81") == "75000"
    query(None, "CREATE DATABASE legacy_scope_restore CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    subprocess.run([*client, "legacy_scope_restore"], input=before, check=True)
    assert subprocess.check_output([*dump, "legacy_scope_restore"]) == before
    print("PASS legacy scope upgrade, invalid ownership rejected before DDL, balance preserved, backup restored")
