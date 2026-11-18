"""
Unit tests for security.py.
Pure unit tests without database access.
"""
import pytest

from core.security import (
    BCRYPT_ROUNDS,
    hash_password,
    verify_password,
    needs_rehash,
    rehash_if_needed,
    is_valid_email,
    is_valid_password,
    is_valid_phone,
    is_supabase_url,
    is_safe_filename,
    detect_file_type,
    validate_file_magic,
    sanitize_text,
    sanitize_html,
)


# Password hashing tests

class TestPasswordHashing:

    def test_bcrypt_default_rounds_is_12(self):
        """Verify that default BCRYPT_ROUNDS is 12 (production value)."""
        # Note: conftest monkeypatches BCRYPT_ROUNDS=4, so reload the module to inspect the default.
        import importlib
        import core.security as sec_mod
        importlib.reload(sec_mod)
        assert sec_mod.BCRYPT_ROUNDS == 12
        # Reload again so monkeypatch behavior continues for other tests.
        importlib.reload(sec_mod)

    def test_hash_password_returns_bcrypt_format(self):
        """Hash must start with $2b$ (bcrypt format)."""
        h = hash_password("TestPass123")
        assert h.startswith("$2b$")
        assert len(h) == 60

    def test_hash_password_produces_unique_hashes(self):
        """Hashing the same password twice yields different hashes due to random salts."""
        h1 = hash_password("TestPass123")
        h2 = hash_password("TestPass123")
        assert h1 != h2

    def test_hash_password_short_raises(self):
        """Password shorter than 8 characters raises ValueError."""
        with pytest.raises(ValueError, match="at least 8 characters"):
            hash_password("short")

    def test_hash_password_empty_raises(self):
        """Empty password raises ValueError."""
        with pytest.raises(ValueError):
            hash_password("")

    def test_hash_password_8_chars_ok(self):
        """Password of exactly 8 characters succeeds."""
        h = hash_password("Pass1234")
        assert h.startswith("$2b$")

    def test_verify_password_correct(self):
        """Correct password returns True."""
        h = hash_password("TestPass123")
        assert verify_password("TestPass123", h) is True

    def test_verify_password_wrong(self):
        """Incorrect password returns False."""
        h = hash_password("TestPass123")
        assert verify_password("WrongPass456", h) is False

    def test_verify_password_empty_plain(self):
        """Empty plaintext password returns False."""
        h = hash_password("TestPass123")
        assert verify_password("", h) is False

    def test_verify_password_empty_hash(self):
        """Empty hash returns False."""
        assert verify_password("TestPass123", "") is False

    def test_verify_password_invalid_hash_format(self):
        """Malformed hash format returns False without raising."""
        assert verify_password("TestPass123", "not_a_hash") is False

    def test_needs_rehash_returns_false_for_cost_12(self):
        """Hash with standard cost 12 does not need rehashing."""
        # Generate a cost-12 hash directly using bcrypt
        import bcrypt
        salt = bcrypt.gensalt(rounds=12)
        h = bcrypt.hashpw(b"TestPass123", salt).decode()
        assert needs_rehash(h) is False

    def test_needs_rehash_returns_true_for_cost_10(self, monkeypatch):
        """Outdated cost-10 hash requires rehashing."""
        import core.security as sec_mod
        # Override monkeypatch to use production cost 12 for rehash testing
        monkeypatch.setattr(sec_mod, "BCRYPT_ROUNDS", 12)

        import bcrypt
        salt = bcrypt.gensalt(rounds=10)
        h = bcrypt.hashpw(b"TestPass123", salt).decode()
        assert needs_rehash(h) is True

    def test_needs_rehash_invalid_format(self):
        """Invalid hash format returns True (requires rehash)."""
        assert needs_rehash("garbage") is True
        assert needs_rehash("") is True

    def test_rehash_if_needed_returns_new_hash_for_old(self, monkeypatch):
        """Outdated hash is rehashed and returns a new hash."""
        import core.security as sec_mod
        monkeypatch.setattr(sec_mod, "BCRYPT_ROUNDS", 12)

        import bcrypt
        salt = bcrypt.gensalt(rounds=10)
        old_hash = bcrypt.hashpw(b"TestPass123", salt).decode()
        new_hash = rehash_if_needed("TestPass123", old_hash)
        assert new_hash is not None
        assert new_hash != old_hash
        assert verify_password("TestPass123", new_hash) is True

    def test_rehash_if_needed_returns_none_for_current(self):
        """Up-to-date hash does not need rehashing and returns None."""
        import bcrypt
        salt = bcrypt.gensalt(rounds=12)
        h = bcrypt.hashpw(b"TestPass123", salt).decode()
        assert rehash_if_needed("TestPass123", h) is None


# Email validation tests

class TestEmailValidation:

    @pytest.mark.parametrize("email", [
        "user@example.com",
        "test.user@example.com",
        "test+tag@example.co.uk",
        "a@b.co",
        "user123@test-domain.com",
    ])
    def test_valid_emails(self, email):
        assert is_valid_email(email) is True

    @pytest.mark.parametrize("email", [
        "",
        None,
        "not-an-email",
        "@example.com",
        "user@",
        "user@.com",
        "user @example.com",
        "user@example",
    ])
    def test_invalid_emails(self, email):
        assert is_valid_email(email) is False


# Password validation tests

class TestPasswordValidation:

    def test_valid_password(self):
        ok, msg = is_valid_password("TestPass123")
        assert ok is True
        assert msg == ""

    @pytest.mark.parametrize("password,expected_msg", [
        ("", "at least 8 characters"),
        (None, "at least 8 characters"),
        ("short1", "at least 8 characters"),
        ("a" * 129, "too long"),
        ("alllowercase", "at least one number"),  # Missing digit
        ("12345678", "at least one letter"),      # Missing letter
    ])
    def test_invalid_passwords(self, password, expected_msg):
        ok, msg = is_valid_password(password)
        assert ok is False
        assert expected_msg in msg

    def test_password_boundary_128_chars(self):
        """Exactly 128 characters is accepted."""
        pwd = "A" + "a" * 126 + "1"
        assert len(pwd) == 128
        ok, _ = is_valid_password(pwd)
        assert ok is True

    def test_password_boundary_129_chars(self):
        """129 characters exceeds the limit and is rejected."""
        pwd = "A" + "a" * 127 + "1"
        assert len(pwd) == 129
        ok, _ = is_valid_password(pwd)
        assert ok is False


# Phone validation tests

class TestPhoneValidation:

    @pytest.mark.parametrize("phone", [
        "+66891234567",      # E.164
        "+14155552671",      # US
        "0891234567",        # TH mobile
        "021234567",         # TH landline
        "+66 89 123 4567",   # spaces
        "089-123-4567",      # dashes
    ])
    def test_valid_phones(self, phone):
        assert is_valid_phone(phone) is True

    @pytest.mark.parametrize("phone", [
        "",
        None,
        "123",
        "abc",
        "+1234567890123456",  # Exceeds E.164 max length
        "08123456789012",     # Exceeds Thai phone length
        "phone number",
    ])
    def test_invalid_phones(self, phone):
        assert is_valid_phone(phone) is False


# Supabase URL validation tests

class TestSupabaseUrl:

    @pytest.mark.parametrize("url", [
        "https://xxx.supabase.co/storage/v1/object/public/resumes/abc.pdf",
        "https://wmmgtejbpzznqgswuvac.supabase.co/storage/v1/object/public/avatars/a.png",
    ])
    def test_valid_supabase_urls(self, url):
        assert is_supabase_url(url) is True

    @pytest.mark.parametrize("url", [
        "",
        None,
        "http://xxx.supabase.co/storage/v1/object/public/x",  # Uses HTTP instead of HTTPS
        "https://evil.com/storage/v1/object/public/x",       # Invalid domain
        "https://xxx.supabase.co/other/path",                # Invalid path
        "https://xxx.supabase.co.evil.com/storage/v1/object/public/x",  # fake
        "not a url",
    ])
    def test_invalid_urls(self, url):
        assert is_supabase_url(url) is False


# Filename safety tests

class TestFilenameSafety:

    @pytest.mark.parametrize("filename", [
        "resume.pdf",
        "my_resume_v2.pdf",
        "Resume-2024.PDF",
        "file with spaces.pdf",
        "文档.pdf",
    ])
    def test_safe_filenames(self, filename):
        assert is_safe_filename(filename) is True

    @pytest.mark.parametrize("filename", [
        "",
        None,
        "../etc/passwd",
        "..\\windows\\system32",
        "file/with/slash.pdf",
        "file\\with\\backslash.pdf",
        "file\x00null.pdf",
        "file%2e%2e.pdf",
        "file%2f.pdf",
        "a" * 256 + ".pdf",  # Exceeds 255-character limit
    ])
    def test_unsafe_filenames(self, filename):
        assert is_safe_filename(filename) is False


# File magic bytes tests

class TestFileMagic:

    def test_detect_pdf(self):
        assert detect_file_type(b"%PDF-1.4\n\x00\x00\x00\x00") == "pdf"

    def test_detect_png(self):
        assert detect_file_type(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00") == "png"

    def test_detect_jpg(self):
        # JPEG magic bytes (ff d8 ff); requires at least 8 bytes
        assert detect_file_type(b"\xff\xd8\xff\xe0\x00\x10JFIF") == "jpg"

    def test_detect_gif87(self):
        assert detect_file_type(b"GIF87a\x00\x00\x00\x00") == "gif"

    def test_detect_gif89(self):
        assert detect_file_type(b"GIF89a\x00\x00\x00\x00") == "gif"

    def test_detect_webp(self):
        # RIFF + 4 bytes size + WEBP + VP8
        assert detect_file_type(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"

    def test_detect_unknown(self):
        assert detect_file_type(b"random bytes here") is None

    def test_detect_empty(self):
        assert detect_file_type(b"") is None
        assert detect_file_type(b"abc") is None  # < 8 bytes

    def test_validate_magic_pdf_ok(self):
        assert validate_file_magic(b"%PDF-1.4\n\x00\x00\x00\x00", ["pdf"]) is True

    def test_validate_magic_pdf_wrong_type(self):
        """File with .pdf extension but PNG magic bytes returns False."""
        assert validate_file_magic(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00", ["pdf"]) is False

    def test_validate_magic_multiple_allowed(self):
        assert validate_file_magic(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x00", ["png", "jpg"]) is True
        assert validate_file_magic(b"\xff\xd8\xff\xe0\x00\x10JFIF", ["png", "jpg"]) is True
        assert validate_file_magic(b"%PDF-1.4\n\x00\x00\x00\x00", ["png", "jpg"]) is False


# Sanitization tests

class TestSanitization:

    def test_sanitize_text_removes_html(self):
        assert sanitize_text("<script>alert('xss')</script>Hello") == "alert('xss')Hello"

    def test_sanitize_text_strips_tags(self):
        assert sanitize_text("<b>Bold</b> text") == "Bold text"

    def test_sanitize_text_max_length(self):
        long_text = "a" * 2000
        result = sanitize_text(long_text, max_length=100)
        assert len(result) == 100

    def test_sanitize_text_empty(self):
        assert sanitize_text("") == ""
        assert sanitize_text(None) == ""

    def test_sanitize_text_trims_whitespace(self):
        assert sanitize_text("  hello  ") == "hello"

    def test_sanitize_html_allows_safe_tags(self):
        result = sanitize_html("<b>Bold</b> <i>italic</i>")
        assert "<b>" in result
        assert "<i>" in result

    def test_sanitize_html_removes_script(self):
        result = sanitize_html("<script>alert(1)</script><p>Safe</p>")
        assert "<script>" not in result
        assert "<p>Safe</p>" in result

    def test_sanitize_html_empty(self):
        assert sanitize_html("") == ""
        assert sanitize_html(None) == ""
