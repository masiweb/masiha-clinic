import hashlib
import unittest

from media import (
    MediaError,
    image_extension,
    media_identity_hash,
    media_source_key,
    normalized_media_url,
    normalize_jalali_date,
    sniff_image_mime,
)


class MediaHelpersTest(unittest.TestCase):
    def test_jalali_date_normalizes_persian_and_arabic_digits(self):
        self.assertEqual(normalize_jalali_date("۱۴۰۵/۰۹/۰۴"), "1405/09/04")
        self.assertEqual(normalize_jalali_date("١٤٠٥-٩-٤"), "1405/09/04")
        self.assertEqual(normalize_jalali_date("تاریخ نامشخص"), "")
        self.assertEqual(normalize_jalali_date("1405/13/01"), "")

    def test_source_key_is_stable_and_separates_gallery_from_visit(self):
        digest = hashlib.sha256(b"image").hexdigest()
        gallery = media_source_key("a" * 64, "gallery", None, "۱۴۰۵/۰۹/۰۴", digest)
        retry = media_source_key("a" * 64, "gallery", None, "1405/09/04", digest)
        visit = media_source_key("a" * 64, "appointment", 3, "1405/09/04", digest, "50218124")
        moved_visit = media_source_key("a" * 64, "appointment", 9, "1405/09/04", digest, "50218124")
        self.assertEqual(gallery, retry)
        self.assertNotEqual(gallery, visit)
        self.assertEqual(visit, moved_visit)

    def test_image_signature_is_verified(self):
        self.assertEqual(sniff_image_mime(b"\xff\xd8\xff" + b"0" * 16), "image/jpeg")
        self.assertEqual(sniff_image_mime(b"\x89PNG\r\n\x1a\n" + b"0" * 16), "image/png")
        self.assertEqual(sniff_image_mime(b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 16), "image/webp")
        self.assertEqual(sniff_image_mime(b"GIF89a"+b"0"*20), "image/gif")
        self.assertEqual(sniff_image_mime(b"II*\x00"+b"0"*20), "image/tiff")
        self.assertEqual(sniff_image_mime(b"BM"+b"0"*30), "image/bmp")
        self.assertEqual(sniff_image_mime(b"%PDF-1.7"), "application/pdf")
        with self.assertRaisesRegex(MediaError,"media_html_response"):
            sniff_image_mime(b"<html>not an image</html>")
        with self.assertRaisesRegex(MediaError,"media_svg_placeholder"):
            sniff_image_mime(b"<svg>not a patient document</svg>")

    def test_storage_error_codes_are_classified(self):
        for code,expected in [(b"AccessDenied","media_access_denied"),(b"ExpiredToken","media_link_expired"),(b"SignatureDoesNotMatch","media_signature_mismatch"),(b"NoSuchKey","media_not_found"),(b"Other","media_xml_response")]:
            with self.assertRaisesRegex(MediaError,expected):
                sniff_image_mime(b'<?xml version="1.0"?><Error><Code>'+code+b'</Code></Error>')

    def test_url_hash_ignores_signed_query(self):
        one = media_identity_hash("https://app.boghrat.com/files/a.jpg?token=one", "https://app.boghrat.com/")
        two = media_identity_hash("https://app.boghrat.com/files/a.jpg?token=two", "https://app.boghrat.com/")
        self.assertEqual(one, two)
        with self.assertRaises(MediaError):
            media_identity_hash("http://app.boghrat.com/files/a.jpg", "https://app.boghrat.com/")
        with self.assertRaises(MediaError):
            media_identity_hash("https://127.0.0.1/internal", "https://app.boghrat.com/")

        self.assertEqual(
            normalized_media_url("https://s3.afranet.net/bucket/image.jpg?signature=x", "https://app.boghrat.com/"),
            "https://s3.afranet.net/bucket/image.jpg?signature=x",
        )
        with self.assertRaises(MediaError):
            normalized_media_url("https://cdn.afranet.net/bucket/image.jpg", "https://app.boghrat.com/")

    def test_extension_mapping(self):
        self.assertEqual(image_extension("image/jpeg"), "jpg")
        self.assertEqual(image_extension("image/png"), "png")
        self.assertEqual(image_extension("image/webp"), "webp")
        self.assertEqual(image_extension("text/html"), "")


if __name__ == "__main__":
    unittest.main()
