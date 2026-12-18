<?php
/**
 * Plugin Name: FastRack Media
 * Description: Keeps the Media Library in step with what FastRack publishes to this site.
 * Version: 1.0.0
 * Author: Florian Dheer
 *
 * FastRack (Business > Channels) links a project's publish folder into
 * wp-content/uploads/fastrack/<channel>/<project>: a folder junction, so the
 * files stay in the project and nothing is copied. This must-use plugin
 * (wp-content/mu-plugins/, loads without activating) does the WordPress side:
 *
 *   - Opening wp-admin (at most once a minute, or right away with
 *     ?fastrack_sync=1) adds every new file under uploads/fastrack to the
 *     Media Library, and drops library entries whose file left the project.
 *   - WordPress makes no resized, "-scaled" or rotated copies of these files:
 *     they would be written into the project folder. What's in the project
 *     is what the site serves, so put web-sized files in the publish folder.
 *   - WordPress never deletes these files from disk, also not when you
 *     delete one from the Media Library: they are the project's files.
 *
 * Installed and updated by FastRack; edit the copy in FastRack's
 * modules/channels_assets, not this one.
 */

if (!defined('ABSPATH')) {
    exit;
}

const FASTRACK_MEDIA_DIR = 'fastrack';

/** The uploads/fastrack folder, with forward slashes and a trailing slash. */
function fastrack_media_base() {
    $uploads = wp_get_upload_dir();
    return trailingslashit(wp_normalize_path($uploads['basedir'])) . FASTRACK_MEDIA_DIR . '/';
}

/** Whether a file path lies under uploads/fastrack. */
function fastrack_media_is_ours($file) {
    if (!is_string($file) || $file === '') {
        return false;
    }
    return stripos(wp_normalize_path($file), fastrack_media_base()) === 0;
}

// --- Never write into or delete from a project folder ---------------------

add_filter('intermediate_image_sizes_advanced', function ($sizes, $image_meta = null, $attachment_id = 0) {
    $file = $attachment_id ? get_attached_file($attachment_id) : '';
    return fastrack_media_is_ours($file) ? array() : $sizes;
}, 10, 3);

add_filter('big_image_size_threshold', function ($threshold, $imagesize = null, $file = '', $attachment_id = 0) {
    return fastrack_media_is_ours($file) ? false : $threshold;
}, 10, 4);

add_filter('wp_image_maybe_exif_rotate', function ($orientation, $file = '') {
    return fastrack_media_is_ours($file) ? false : $orientation;
}, 10, 2);

// wp_delete_file() unlinks whatever this filter returns; empty means "keep".
add_filter('wp_delete_file', function ($file) {
    return fastrack_media_is_ours($file) ? '' : $file;
});

// --- Media Library sync ----------------------------------------------------

/**
 * Every file below $dir (forward slashes), skipping dot-files. Walked with
 * scandir/is_dir on purpose: PHP's RecursiveDirectoryIterator reports a
 * Windows junction as an unknown file type and doesn't go into it, while
 * is_dir() and scandir() follow it.
 */
function fastrack_media_files($dir, $depth = 0) {
    $out = array();
    if ($depth > 8) {
        return $out;
    }
    $names = @scandir($dir);
    if ($names === false) {
        return $out;
    }
    foreach ($names as $name) {
        if ($name === '' || $name[0] === '.') {
            continue;
        }
        $path = rtrim($dir, '/') . '/' . $name;
        if (is_dir($path)) {
            $out = array_merge($out, fastrack_media_files($path, $depth + 1));
        } elseif (is_file($path)) {
            $out[] = $path;
        }
    }
    return $out;
}

add_action('admin_init', 'fastrack_media_sync');

function fastrack_media_sync() {
    if (wp_doing_ajax() || !current_user_can('upload_files')) {
        return;
    }
    $forced = isset($_GET['fastrack_sync']);
    if (!$forced && get_transient('fastrack_media_synced')) {
        return;
    }
    set_transient('fastrack_media_synced', 1, MINUTE_IN_SECONDS);

    $uploads = wp_get_upload_dir();
    $basedir = trailingslashit(wp_normalize_path($uploads['basedir']));
    $base = fastrack_media_base();
    if (!is_dir($base)) {
        return;
    }
    require_once ABSPATH . 'wp-admin/includes/image.php';
    require_once ABSPATH . 'wp-admin/includes/media.php';

    global $wpdb;
    $known = array();
    $rows = $wpdb->get_results($wpdb->prepare(
        "SELECT post_id, meta_value FROM {$wpdb->postmeta} WHERE meta_key = '_wp_attached_file' AND meta_value LIKE %s",
        $wpdb->esc_like(FASTRACK_MEDIA_DIR . '/') . '%'
    ));
    foreach ($rows as $row) {
        $known[$row->meta_value] = (int) $row->post_id;
    }

    $added = 0;
    $removed = 0;
    $found = array();
    foreach (fastrack_media_files($base) as $path) {
        $name = basename($path);
        $type = wp_check_filetype($name);
        if (empty($type['type'])) {
            continue;
        }
        $relative = ltrim(substr($path, strlen($basedir)), '/');
        $found[$relative] = true;
        if (isset($known[$relative])) {
            continue;
        }
        $id = wp_insert_attachment(array(
            'guid'           => trailingslashit($uploads['baseurl']) . $relative,
            'post_mime_type' => $type['type'],
            'post_title'     => preg_replace('/\.[^.]+$/', '', $name),
            'post_content'   => '',
            'post_status'    => 'inherit',
            'post_author'    => get_current_user_id(),
        ), $path, 0, true);
        if (is_wp_error($id)) {
            continue;
        }
        // Relative, with forward slashes, whatever the server's separators.
        update_post_meta($id, '_wp_attached_file', $relative);
        wp_update_attachment_metadata($id, wp_generate_attachment_metadata($id, $path));
        $added++;
    }

    // A file that left the project (or a project taken off the site) leaves
    // the library. Its file is gone already; nothing is deleted on disk.
    foreach ($known as $relative => $id) {
        if (!isset($found[$relative]) && !file_exists($basedir . $relative)) {
            wp_delete_attachment($id, true);
            $removed++;
        }
    }

    if ($added || $removed) {
        set_transient('fastrack_media_notice', array($added, $removed), MINUTE_IN_SECONDS);
    }
}

add_action('admin_notices', function () {
    $counts = get_transient('fastrack_media_notice');
    if (!$counts) {
        return;
    }
    delete_transient('fastrack_media_notice');
    list($added, $removed) = $counts;
    $parts = array();
    if ($added) {
        $parts[] = sprintf('%d added', $added);
    }
    if ($removed) {
        $parts[] = sprintf('%d removed', $removed);
    }
    printf('<div class="notice notice-info is-dismissible"><p>FastRack Media: %s.</p></div>',
        esc_html(implode(', ', $parts)));
});
