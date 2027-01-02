"""Deployment helper checks; no Nginx, DNS, certificate or server is changed."""

from pathlib import Path
import tempfile
import unittest

from scripts.render_deploy_config import checked_domain, render_config, write_new_config


class NginxConfigurationTests(unittest.TestCase):
    def test_rejects_directives_urls_wildcards_and_ip_addresses(self):
        for candidate in ("site.example.com; root /tmp", "example.com\nserver", "https://site.example.com", "*.example.com", "192.0.2.1", "localhost", "site.example.com:8091", "site_example.com"):
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                checked_domain(candidate)

    def test_accepts_and_normalizes_hostname_without_inserting_directives(self):
        self.assertEqual(checked_domain("Drive.Example.COM."), "drive.example.com")
        self.assertTrue(checked_domain("图片.example.com").startswith("xn--"))

    def test_http_bootstrap_does_not_publish_demo_or_require_a_certificate(self):
        result = render_config("photos.example.org", "http", 8092)
        self.assertIn("server_name photos.example.org;", result)
        self.assertNotIn("proxy_pass", result)
        self.assertIn("return 503", result)
        self.assertIn("location ^~ /.well-known/acme-challenge/", result)
        self.assertNotIn("ssl_certificate ", result)
        self.assertNotIn("listen 443", result)
        self.assertIn("try_files $uri =404;", result)

    def test_https_preserves_acme_and_routes_originals_through_application(self):
        result = render_config("photos.example.org", "https", 8092)
        self.assertIn("proxy_pass http://127.0.0.1:8092;", result)
        self.assertIn("location / {\n        return 301 https://photos.example.org$request_uri;", result)
        self.assertIn("location ^~ /.well-known/acme-challenge/", result)
        self.assertIn("/etc/letsencrypt/live/photos.example.org/fullchain.pem", result)
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", result)
        self.assertNotIn("root /app/content", result)
        self.assertNotIn("alias /", result)
        self.assertIn("proxy_cache off;", result)

    def test_https_lets_through_every_image_the_editor_accepts(self):
        import re
        from app.page import MAX_UPLOAD_BYTES
        result = render_config("photos.example.org", "https", 8092)
        size = re.search(r"client_max_body_size (\d+)([km]?);", result)
        self.assertIsNotNone(size, "the HTTPS site must cap request bodies")
        number, unit = int(size.group(1)), size.group(2)
        nginx_limit = number * {"": 1, "k": 1024, "m": 1024 * 1024}[unit]
        self.assertGreater(nginx_limit, 0, "0 would switch nginx's cap off")
        self.assertGreaterEqual(nginx_limit, MAX_UPLOAD_BYTES)

    def test_https_lets_whole_videos_through_on_the_upload_path_only(self):
        import re
        from app.videos import MAX_BYTES
        result = render_config("photos.example.org", "https", 8092)
        block = re.search(r"location ~ /api/videos\$ \{(.*?)\n    \}", result, re.S).group(1)
        self.assertEqual(int(re.search(r"client_max_body_size (\d+)m;", block).group(1)) * 1024 * 1024, MAX_BYTES)
        self.assertIn("proxy_request_buffering off;", block)   # a stranger's upload is refused before it is received
        self.assertEqual(re.findall(r"client_max_body_size (\w+);", result), ["5m", "200m"])

    def test_https_keeps_one_video_from_taking_the_whole_line(self):
        import re
        result = render_config("photos.example.org", "https", 8092)
        block = re.search(r"location /video/ \{(.*?)\n    \}", result, re.S).group(1)
        rate = int(re.search(r"limit_rate (\d+)k;", block).group(1)) * 1024 * 8
        self.assertGreater(rate, 1_200_000, "slower than the video itself: it would stutter")
        self.assertLess(rate * 2, 3_000_000, "two viewers must fit in the 3 Mbps line")
        self.assertIn("proxy_pass http://127.0.0.1:8092;", block)

    def test_https_compresses_scripts_and_the_feed_and_nothing_with_a_secret(self):
        """An answer that holds a secret must not be compressed: its length could give the secret away (BREACH)."""
        import re
        result = render_config("photos.example.org", "https", 8092)
        blocks = dict(re.findall(r"location ([^{]+?) \{(.*?)\n    \}", result[result.index("listen 443"):], re.S))
        self.assertEqual({place for place, block in blocks.items() if "gzip on;" in block}, {"/assets/", "= /api/social/posts"})
        self.assertEqual(result.count("gzip on;"), 2)
        for place, kinds in (("/assets/", ("text/css", "text/javascript")), ("= /api/social/posts", ("application/json",))):
            with self.subTest(place=place):
                types = re.search(r"gzip_types ([^;]+);", blocks[place]).group(1).split()
                self.assertLessEqual(set(kinds), set(types))
                self.assertIn("gzip_vary on;", blocks[place])
                self.assertIn("proxy_pass http://127.0.0.1:8092;", blocks[place])

    def test_every_https_location_passes_the_real_visitor_address(self):
        """nginx drops inherited proxy_set_header lines as soon as a location sets its own."""
        import re
        result = render_config("photos.example.org", "https", 8092)
        site = re.sub(r"#.*", "", result[result.index("listen 443"):])
        self.assertEqual(site.count("proxy_set_header X-Forwarded-For $remote_addr;"), 1)
        self.assertGreater(site.index("location "), site.rindex("proxy_set_header"))

    def test_never_overwrites_existing_file_or_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.conf"
            write_new_config(path, "original")
            with self.assertRaises(FileExistsError):
                write_new_config(path, "replacement")
            self.assertEqual(path.read_text(), "original")
            link = Path(directory) / "link.conf"
            link.symlink_to(path)
            with self.assertRaises(FileExistsError):
                write_new_config(link, "replacement")
            self.assertEqual(path.read_text(), "original")

    def test_rejects_invalid_phase_and_port(self):
        for phase, port in (("tls", 8091), ("http", 0), ("https", 65536)):
            with self.subTest(phase=phase, port=port), self.assertRaises(ValueError):
                render_config("drive.example.com", phase, port)



class DeployScriptTests(unittest.TestCase):
    """scripts/deploy.sh runs on a shared server: it must parse and stay in PaidDrive's lane."""
    SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy.sh"

    def test_script_parses_and_is_executable(self):
        import os, shutil, subprocess
        self.assertTrue(os.access(self.SCRIPT, os.X_OK))
        if shutil.which("bash"):
            subprocess.run(["bash", "-n", str(self.SCRIPT)], check=True)

    def test_only_paiddrive_paths_are_written_and_shared_services_are_never_restarted(self):
        text = self.SCRIPT.read_text("utf-8")
        self.assertIn("/etc/nginx/conf.d/paiddrive.conf", text)
        for forbidden in ("systemctl restart", "systemctl stop", "docker system prune", "docker image prune",
                          "rm -rf", "git clean", "git reset --hard", "nginx.conf\n", "setenforce"):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertIn("nginx -t", text)
        self.assertIn("never served publicly", text)  # https refuses demo mode

    def test_the_tests_of_a_release_see_every_folder_they_read(self):
        text = self.SCRIPT.read_text("utf-8")
        for folder in ("tests", "deploy", ".agents"):
            self.assertIn(f'-v "$ROOT/{folder}:/app/{folder}:ro,Z"', text)

    def test_release_tests_run_in_parallel_and_give_way_to_the_live_site(self):
        text = self.SCRIPT.read_text("utf-8")
        self.assertIn('"$IMAGE" tests/run_parallel.py', text)
        self.assertRegex(text, r"docker run [^\n]*--cpu-shares 128\b")   # the site's container has 1024

    def test_update_applies_env_changes_when_the_code_is_already_current(self):
        """Editing .env (e.g. APP_MODE=live) and running update must restart with it."""
        import os, shutil, subprocess
        if not (shutil.which("bash") and shutil.which("git")):
            self.skipTest("needs bash and git")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            git = lambda *a, cwd=tmp: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
            git("init", "-q", "--bare", "-b", "main", "origin.git")
            root = tmp / "checkout"
            git("clone", "-q", str(tmp / "origin.git"), str(root))
            Path(root, "README").write_text("x")
            git("add", "README", cwd=root)
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x", cwd=root)
            git("push", "-q", "origin", "HEAD:main", cwd=root)
            Path(root, ".env").write_text("APP_MODE=live\nADMIN_PATH=abcdefgh\n")
            (tmp / "data").mkdir()
            bin_dir, calls = tmp / "bin", tmp / "docker-calls"
            bin_dir.mkdir()
            Path(bin_dir, "docker").write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\necho sha256:old\n')
            Path(bin_dir, "curl").write_text('#!/bin/sh\necho \'{"status":"ok"}\'\n')
            for stub in bin_dir.iterdir():
                stub.chmod(0o755)
            result = subprocess.run(
                ["bash", str(self.SCRIPT), "update"], capture_output=True, text=True, timeout=60,
                env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "PD_ROOT": str(root),
                     "PD_DATA": str(tmp / "data"), "SUDO": ""})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            recreated = [line for line in calls.read_text().splitlines() if line.startswith("compose up")]
            self.assertTrue(recreated, "the container must be recreated so it reads .env again")
            self.assertIn("--force-recreate", recreated[-1])
            self.assertIn("--no-build", recreated[-1])

    def test_update_names_edits_hidden_from_git_before_it_starts(self):
        """A file marked skip-worktree looks clean in `git status`, then blocks the checkout."""
        import os, shutil, subprocess
        if not (shutil.which("bash") and shutil.which("git")):
            self.skipTest("needs bash and git")
        for flag in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as root:
                git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)
                git("init", "-q")
                Path(root, "Dockerfile").write_text("x")
                git("add", "Dockerfile")
                git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")
                git("update-index", flag, "Dockerfile")
                Path(root, "Dockerfile").write_text("edited")
                Path(root, ".env").write_text("APP_MODE=live\nADMIN_PATH=abcdefgh\n")
                Path(root, "server-data").mkdir()
                result = subprocess.run(["bash", str(self.SCRIPT), "update"], capture_output=True, text=True,
                                        env={**os.environ, "PD_ROOT": root, "PD_DATA": str(Path(root, "server-data")), "SUDO": ""})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("STOP:", result.stderr)
                self.assertIn("Dockerfile", result.stderr)
                self.assertNotIn("Backup first", result.stdout)

    def test_video_backup_is_separate_and_skips_unfinished_files(self):
        import os, shutil, subprocess, tarfile
        if not shutil.which("bash"):
            self.skipTest("needs bash")
        with tempfile.TemporaryDirectory() as root:
            data = Path(root, "server-data")
            (data / "data" / "videos").mkdir(parents=True)
            (data / "data" / "backups").mkdir()
            for name in ("a.mp4", "a.jpg", "b.source", "c.part"):
                (data / "data" / "videos" / name).write_text(name)
            result = subprocess.run(["bash", str(self.SCRIPT), "backup-videos"], capture_output=True, text=True,
                                    env={**os.environ, "PD_ROOT": root, "PD_DATA": str(data), "SUDO": "",
                                         "COPYFILE_DISABLE": "1"})   # macOS tar adds ._ files
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            archive, = (data / "data" / "backups").iterdir()
            with tarfile.open(archive) as tar:
                self.assertEqual(sorted(m.name for m in tar if m.isfile()), ["videos/a.jpg", "videos/a.mp4"])

    def test_the_image_has_the_video_converter(self):
        dockerfile = self.SCRIPT.parents[1] / "Dockerfile"
        if not dockerfile.is_file():   # inside the image itself, where ffmpeg must simply be there
            import shutil
            self.assertTrue(shutil.which("ffmpeg") and shutil.which("ffprobe"))
            return
        self.assertRegex(dockerfile.read_text("utf-8"), r"apt-get install [^\n]*ffmpeg")

    def test_install_refuses_unsupported_settings_before_creating_anything(self):
        import os, shutil, subprocess
        if not shutil.which("bash"):
            self.skipTest("needs bash")
        cases = {
            "ZPAY_PAY_TYPE": "APP_MODE=live\nZPAY_PAY_TYPE=wxpay\n",
            "ADMIN_PATH": "APP_MODE=live\nADMIN_USERNAME=owner\n",
        }
        for named, env_text in cases.items():
            with self.subTest(named=named), tempfile.TemporaryDirectory() as root:
                Path(root, ".env").write_text(env_text)
                data = Path(root, "server-data")
                result = subprocess.run(
                    ["bash", str(self.SCRIPT), "install"], capture_output=True, text=True,
                    env={**os.environ, "PD_ROOT": root, "PD_DATA": str(data), "SUDO": ""})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("STOP:", result.stderr)
                self.assertIn(named, result.stderr)
                self.assertFalse(data.exists(), "nothing may be created on refusal")


if __name__ == "__main__":
    unittest.main()
