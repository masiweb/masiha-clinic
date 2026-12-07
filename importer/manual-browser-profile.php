<?php
declare(strict_types=1);
// Return only the account-scoped profile key; never expose account credentials.
if (PHP_SAPI !== 'cli') { exit(1); }
$config=require '/etc/masiha-clinic/config.php';
$db=new PDO($config['dsn'],$config['user'],$config['password'],[PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION]);
$c=$db->query('SELECT username,source_url,clinic_name FROM import_connections WHERE id=1')->fetch(PDO::FETCH_ASSOC);
if (!$c || trim($c['username'])==='' || trim($c['clinic_name'])==='') {
 fwrite(STDERR,"Configure the Boghrat account and clinic in the admin panel first.\n"); exit(1);
}
echo hash('sha256',$c['username'].'|'.$c['source_url'].'|'.$c['clinic_name']);
