<?php
declare(strict_types=1);
// Called only by the local operator CLI in a private directory.
if (PHP_SAPI !== 'cli' || $argc !== 4) {
    exit(2);
}
try {
    $key = openssl_pkey_new(['private_key_type' => OPENSSL_KEYTYPE_EC, 'curve_name' => 'prime256v1']);
    if (!$key) {
        throw new RuntimeException('Cannot generate VAPID key.');
    }
    $ec = openssl_pkey_get_details($key)['ec'];
    $encode = static function (string $bytes): string {
        return rtrim(strtr(base64_encode($bytes), '+/', '-_'), '=');
    };
    $field = static function (string $bytes): string {
        return str_pad($bytes, 32, "\0", STR_PAD_LEFT);
    };
    $config = [
        'WEB_HOST' => $argv[1], 'API_HOST' => $argv[2], 'MAIL_DOMAIN' => $argv[3],
        'POSTGRES_PASSWORD' => bin2hex(random_bytes(32)),
        'APP_DB_PASSWORD' => bin2hex(random_bytes(32)),
        'EMAIL_AUTH_TOKEN' => bin2hex(random_bytes(32)),
        'ENCRYPT_SECRET' => bin2hex(random_bytes(32)),
        'SECRET_SPECIAL_TOKEN_YAY' => bin2hex(random_bytes(32)),
        'WEB_NOTIFICATIONS_PRIVATE_KEY' => $encode($field($ec['d'])),
        'NEXT_PUBLIC_NOTIFICATIONS_PUBLIC_KEY' => $encode("\x04" . $field($ec['x']) . $field($ec['y'])),
        'EMAIL_SEND_URL' => '', 'EMAIL_DKIM_PRIVATE_KEY' => '',
        'S3_KEY_ID' => '', 'S3_SECRET_ACCESS_KEY' => '', 'S3_URL' => '', 'S3_BUCKET' => 'email',
    ];
    echo "<?php\nreturn " . var_export($config, true) . ";\n";
} catch (Throwable $e) {
    fwrite(STDERR, "Could not initialize EmailThing config; PHP CLI with OpenSSL is required.\n");
    exit(1);
}
