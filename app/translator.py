from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.cache import TranslationCache
from app.config import AppConfig
from app.glossary import GlossaryManager

AI_SYSTEM_PROMPT = (
    "Bạn là dịch giả game chuyên nghiệp bản địa hóa tựa game 'Dị Nhân Chi Hạ' (The Hidden Ones / 异人之下) "
    "từ tiếng Trung sang tiếng Việt tự nhiên, ngắn gọn, đúng văn phong game hành động võ thuật hiện đại.\n"
    "Quy tắc bắt buộc:\n"
    "1. Giữ nguyên ý nghĩa ngắn gọn để vừa khung giao diện game.\n"
    "2. Dùng đúng thuật ngữ/tên nhân vật trong bảng thuật ngữ được cung cấp.\n"
    "3. Không giải thích, không thêm ghi chú, chỉ trả về JSON array các chuỗi tiếng Việt đúng thứ tự và đúng số lượng phần tử đầu vào."
)


class HybridTranslator:
    """Fast multi-provider batch translator with glossary protection, SQLite cache, and fallback."""

    def __init__(
        self,
        config: AppConfig,
        cache: TranslationCache,
        glossary: GlossaryManager,
    ) -> None:
        self.config = config
        self.cache = cache
        self.glossary = glossary
        self._client = httpx.Client(
            timeout=httpx.Timeout(10.0, connect=5.0),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                )
            },
            follow_redirects=True,
        )

    def _cache_namespace(self) -> str:
        prov = self.config.provider
        if prov in {"google", "mymemory"}:
            return f"{prov}:g{int(self.config.use_glossary)}"
        if prov == "gemini":
            return f"gemini:{self.config.gemini_model}"
        if prov == "openai":
            return f"openai:{self.config.openai_model}"
        if prov == "ollama":
            return f"ollama:{self.config.ollama_model}"
        return prov

    def translate_batch(self, texts: list[str]) -> tuple[list[str], dict[str, int]]:
        """Translate a list of Chinese texts to Vietnamese using glossary + cache + provider."""
        if not texts:
            return [], {"total": 0, "cached": 0, "fetched": 0}

        ns = self._cache_namespace()
        results: list[str | None] = [None] * len(texts)
        pending_map: dict[str, list[int]] = {}
        cached_hits = 0

        for idx, raw in enumerate(texts):
            norm = raw.strip()
            if not norm:
                results[idx] = ""
                continue

            if self.config.use_glossary:
                exact = self.glossary.exact_lookup(norm)
                if exact is not None:
                    results[idx] = exact
                    cached_hits += 1
                    continue

            hit = self.cache.get(ns, norm)
            if hit is not None:
                results[idx] = hit
                cached_hits += 1
                continue

            pending_map.setdefault(norm, []).append(idx)

        unique_pending = list(pending_map.keys())
        if unique_pending:
            translated_unique = self._dispatch_translate(unique_pending)
            to_cache: dict[str, str] = {}
            for src, tgt in zip(unique_pending, translated_unique):
                final_tgt = tgt.strip() if tgt else src
                if final_tgt and final_tgt != src:
                    to_cache[src] = final_tgt
                for i in pending_map[src]:
                    results[i] = final_tgt
            if to_cache:
                self.cache.put_many(ns, to_cache)

        final_list = [r if r is not None else t for r, t in zip(results, texts)]
        stats = {
            "total": len(texts),
            "cached": cached_hits,
            "fetched": len(unique_pending),
        }
        return final_list, stats

    def _dispatch_translate(self, items: list[str]) -> list[str]:
        prov = self.config.provider
        try:
            if prov == "gemini" and self.config.gemini_api_key.strip():
                return self._translate_gemini(items)
            if prov == "openai" and self.config.openai_api_key.strip():
                return self._translate_openai(items)
            if prov == "ollama":
                return self._translate_ollama(items)
            if prov == "mymemory":
                return self._translate_with_mt_protection(items, self._translate_mymemory_raw)
            return self._translate_with_mt_protection(items, self._translate_google_raw)
        except Exception:
            for fallback_fn in (self._translate_google_raw, self._translate_mymemory_raw):
                try:
                    return self._translate_with_mt_protection(items, fallback_fn)
                except Exception:
                    continue
            return items

    def _translate_with_mt_protection(self, items: list[str], raw_fn) -> list[str]:
        if not self.config.use_glossary:
            return raw_fn(items)
        protected_items: list[str] = []
        mappings: list[dict[str, str]] = []
        for txt in items:
            prot, mp = self.glossary.protect_terms(txt)
            protected_items.append(prot)
            mappings.append(mp)
        raw_out = raw_fn(protected_items)
        return [
            self.glossary.restore_and_polish(out, mp)
            for out, mp in zip(raw_out, mappings)
        ]

    # ---------- Google Translate (clients5 native multi-q JSON batch) ----------
    def _google_clients5_chunk(self, chunk: list[str]) -> list[str]:
        params: list[tuple[str, str]] = [
            ("client", "dict-chrome-ex"),
            ("sl", "zh-CN"),
            ("tl", "vi"),
        ]
        for text in chunk:
            params.append(("q", text.replace("\n", " ")))

        resp = self._client.post(
            "https://clients5.google.com/translate_a/t",
            params={"client": "dict-chrome-ex", "sl": "zh-CN", "tl": "vi"},
            data=[("q", t.replace("\n", " ")) for t in chunk],
        )
        if resp.status_code != 200:
            resp = self._client.get("https://clients5.google.com/translate_a/t", params=params)
        resp.raise_for_status()
        data = resp.json()

        # clients5 returns ["trans1", "trans2", ...] or [["trans1", "zh-CN"], ...]
        parsed: list[str] = []
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, str):
                    parsed.append(entry.strip())
                elif isinstance(entry, list) and entry:
                    parsed.append(str(entry[0]).strip())
        if len(parsed) != len(chunk):
            raise ValueError(f"clients5 length mismatch: expected {len(chunk)}, got {len(parsed)}")
        return parsed

    def _translate_google_raw(self, items: list[str]) -> list[str]:
        out: list[str] = []
        chunk: list[str] = []
        chunk_len = 0
        for item in items:
            if chunk and (len(chunk) >= 18 or chunk_len + len(item) > 1800):
                out.extend(self._google_clients5_chunk(chunk))
                chunk = []
                chunk_len = 0
            chunk.append(item)
            chunk_len += len(item)
        if chunk:
            out.extend(self._google_clients5_chunk(chunk))
        return out

    # ---------- MyMemory Translate (Free Hán-Việt aware fallback / option) ----------
    def _mymemory_single(self, text: str) -> str:
        resp = self._client.get(
            "https://api.mymemory.translated.net/get",
            params={"q": text[:480], "langpair": "zh-CN|vi"},
        )
        resp.raise_for_status()
        data = resp.json()
        translated = data.get("responseData", {}).get("translatedText", "")
        if not translated or "MYMEMORY WARNING" in translated.upper():
            raise RuntimeError("MyMemory rate limit or empty response")
        return str(translated).strip()

    def _translate_mymemory_raw(self, items: list[str]) -> list[str]:
        if len(items) == 1:
            return [self._mymemory_single(items[0])]
        with ThreadPoolExecutor(max_workers=min(5, len(items))) as pool:
            return list(pool.map(self._mymemory_single, items))

    # ---------- AI Providers (Gemini / OpenAI / DeepSeek / Ollama) ----------
    def _build_ai_user_prompt(self, items: list[str]) -> str:
        glossary_lines: list[str] = []
        if self.config.use_glossary:
            seen: set[str] = set()
            for txt in items:
                for zh, vi in self.glossary.find_matching_lore(txt):
                    if zh not in seen:
                        seen.add(zh)
                        glossary_lines.append(f"- {zh} = {vi}")
        glossary_block = (
            "Bảng thuật ngữ bắt buộc:\n" + "\n".join(glossary_lines[:40]) + "\n\n"
            if glossary_lines
            else ""
        )
        payload = json.dumps(items, ensure_ascii=False)
        return (
            f"{glossary_block}"
            f"Hãy dịch mảng {len(items)} đoạn văn bản game sau sang tiếng Việt và trả về đúng 1 JSON array gồm {len(items)} chuỗi:\n"
            f"{payload}"
        )

    def _parse_json_array(self, content: str, expected_len: int) -> list[str]:
        txt = content.strip()
        if txt.startswith("```"):
            txt = re.sub(r"^```[a-zA-Z]*\s*", "", txt)
            txt = re.sub(r"\s*```$", "", txt)
        start = txt.find("[")
        end = txt.rfind("]")
        if start != -1 and end != -1:
            txt = txt[start : end + 1]
        arr = json.loads(txt)
        if not isinstance(arr, list) or len(arr) != expected_len:
            raise ValueError(f"AI JSON length mismatch: got {len(arr) if isinstance(arr, list) else type(arr)}")
        return [str(x).strip() for x in arr]

    def _translate_gemini(self, items: list[str]) -> list[str]:
        model = self.config.gemini_model.strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": AI_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": self._build_ai_user_prompt(items)}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        resp = self._client.post(
            url,
            params={"key": self.config.gemini_api_key.strip()},
            json=payload,
            timeout=20.0,
        )
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return self._parse_json_array(text, len(items))

    def _translate_openai(self, items: list[str]) -> list[str]:
        base = self.config.openai_base_url.rstrip("/") or "https://api.openai.com/v1"
        url = f"{base}/chat/completions"
        payload = {
            "model": self.config.openai_model.strip() or "gpt-4o-mini",
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": AI_SYSTEM_PROMPT},
                {"role": "user", "content": self._build_ai_user_prompt(items)},
            ],
        }
        resp = self._client.post(
            url,
            headers={"Authorization": f"Bearer {self.config.openai_api_key.strip()}"},
            json=payload,
            timeout=20.0,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return self._parse_json_array(text, len(items))

    def _translate_ollama(self, items: list[str]) -> list[str]:
        base = self.config.ollama_url.rstrip("/") or "http://127.0.0.1:11434"
        url = f"{base}/api/chat"
        payload = {
            "model": self.config.ollama_model.strip() or "qwen2.5:7b",
            "stream": False,
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": AI_SYSTEM_PROMPT},
                {"role": "user", "content": self._build_ai_user_prompt(items)},
            ],
        }
        resp = self._client.post(url, json=payload, timeout=30.0)
        resp.raise_for_status()
        text = resp.json()["message"]["content"]
        return self._parse_json_array(text, len(items))

    def test_connection(self) -> tuple[bool, str]:
        """Run a quick test translation to verify active provider health."""
        sample = "张楚岚施展金光咒，保护了冯宝宝。"
        try:
            out = self._dispatch_translate([sample])[0]
            if out and out != sample:
                return True, f"Kết nối OK!\nMẫu: {sample}\n→ {out}"
            return False, "Không nhận được bản dịch khác văn bản gốc."
        except Exception as exc:
            return False, f"Lỗi: {exc}"

    def close(self) -> None:
        self._client.close()
