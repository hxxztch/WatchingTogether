"""Network media resolution, independent of widgets and playback state."""
import os as _os
import json
import re
import shutil
import subprocess
import urllib.request
import urllib.parse
from app.bilibili import BilibiliClient


class MediaResolver:
    def __init__(self, cookie='', quality=120):
        self.cookie = cookie
        self.quality = quality
        self._bili_api = BilibiliClient()
        self._bili_info = None
        self._resolved_title = ''

    def _fetch_bilibili_streams(self, avid, cid, qn, headers):
        return self._bili_api.fetch_streams(avid, cid, qn, headers, cookie=self.cookie)

    def resolve(self, url):
        bili = self._resolve_bilibili(url)
        resolved = None if bili else self._resolve_ytdlp(url)
        return bili, resolved, self._bili_info, self._resolved_title

    def _resolve_bilibili(self, url):
        """Resolve a Bilibili video URL using the unified stream fetcher.

        Uses DASH by default so that the initial load and quality switches share
        the same playback path.  Falls back to FLV only when DASH is unavailable.
        """
        bvid_match = re.search(r"BV[a-zA-Z0-9]{10}", url)
        if not bvid_match:
            return None
        bvid = bvid_match.group()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://www.bilibili.com/",
        }
        try:
            req = urllib.request.Request(
                f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                resp = json.loads(response.read().decode("utf-8"))
            if resp.get("code") != 0:
                return None
            data = resp["data"]
            avid, cid = data["aid"], data["cid"]
            pages = data.get("pages", [])
            from urllib.parse import urlsplit, parse_qs
            page = int(parse_qs(urlsplit(url).query).get('p', ['1'])[0])
            selected = next((p for p in pages if p.get('page') == page), None)
            if selected:
                cid = selected['cid']
            page_list = [
                (p.get("page", i + 1), p.get("part", "P" + str(i + 1)))
                for i, p in enumerate(pages)
            ]

            video_url, audio_url, actual_qn, quality_map = self._fetch_bilibili_streams(
                avid, cid, self.quality, headers
            )
            if not video_url:
                return None

            title = data.get('title', bvid)
            if selected and len(pages) > 1:
                title += ' · ' + selected.get('part', 'P' + str(page))
            current_desc = quality_map.get(str(actual_qn), str(actual_qn) + "P")

            self._bili_info = {
                "title": title,
                "bvid": bvid,
                "avid": avid,
                "cid": cid,
                "headers": headers,
                "quality_map": quality_map,
                "current_qn": actual_qn,
                "pages": page_list,
                "page_index": max(0, page - 1),
            }

            return {
                "title": title,
                "video_url": video_url,
                "audio_url": audio_url,
                "quality_map": quality_map,
                "current_qn": str(actual_qn),
                "current_desc": current_desc,
                "pages": page_list,
                "page_index": max(0, page - 1),
            }
        except Exception:
            return None


    def _resolve_ytdlp(self, url):
        """Use yt-dlp to resolve a site URL to a direct media URL."""
        if any(urllib.parse.urlsplit(url).path.lower().endswith(e) for e in ('.mp4', '.mkv', '.avi', '.m3u8', '.flv', '.webm', '.mov')):
            return None
        ytdlp = shutil.which('yt-dlp')
        if ytdlp:
            try:
                # Hide console window on Windows
                si = None
                if hasattr(subprocess, 'STARTUPINFO'):
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                flags = 0x08000000 if _os.name == 'nt' else 0  # CREATE_NO_WINDOW
                r = subprocess.run(
                    [ytdlp, '-f', 'best[ext=mp4]/best', '--dump-single-json', '--no-playlist', '--no-warnings', url],
                    capture_output=True, text=True, timeout=60,
                    startupinfo=si, creationflags=flags
                )
                if r.returncode == 0 and r.stdout.strip():
                    info = json.loads(r.stdout)
                    self._resolved_title = info.get('title') or ''
                    return info.get('url') or (info.get('requested_formats') or [{}])[0].get('url')
            except Exception:
                pass
        # Try Python module (fallback)
        try:
            from yt_dlp import YoutubeDL
            with YoutubeDL({'quiet': True, 'no_warnings': True, 'format': 'best', 'socket_timeout': 15, 'retries': 1, 'extractor_retries': 1, 'noplaylist': True}) as ydl:
                info = ydl.extract_info(url, download=False)
                if info:
                    self._resolved_title = info.get('title') or ''
                    u = info.get('url') or (info.get('requested_formats') or [{}])[0].get('url')
                    return u
        except Exception:
            pass
        return None
