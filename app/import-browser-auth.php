<?php
// Only the internal Nginx auth_request location maps to this file.
if (PHP_SAPI !== 'fpm-fcgi' || ($_SERVER['MASIHA_IMPORT_BROWSER_AUTH'] ?? '') !== '1') {
    http_response_code(404);
    exit;
}
require __DIR__.'/bootstrap.php';
$admin = (user()['role'] ?? '') === 'admin';
session_write_close();
http_response_code($admin ? 204 : 403);
