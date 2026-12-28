from __future__ import annotations

import os
from datetime import timedelta

import pending_alert_fix_v27 as base



# V34: chamada narrada independente + recuperação da transmissão no mesmo URL.
from pathlib import Path
import tempfile
from PIL import Image, ImageOps
import daily_video_v19 as video
from youtube_thumbnail_v24 import gerar_capa_live

RESULTS_URL = "https://www.portalsimonsports.com/search/label/Loterias%20Caixa?m=1"


def _broadcasts(token, date):
    items = []
    page = None
    while True:
        params = {"part": "id,snippet,status,contentDetails", "mine": "true", "maxResults": 50}
        if page:
            params["pageToken"] = page
        payload = base.live._request("GET", f"{base.live.API}/liveBroadcasts", token=token, params=params)
        for item in payload.get("items", []):
            snippet = item.get("snippet", {})
            if date in snippet.get("title", "") and base.live.LIVE_MARKER in snippet.get("description", ""):
                items.append(item)
        page = payload.get("nextPageToken")
        if not page:
            return items


def _credentials(cofre_get, cofre_cache):
    for account in base.listar_contas_youtube(cofre_cache):
        get = lambda key, default="": base._cofre_get_safe(cofre_get, "YOUTUBE", key, conta=account, default=default)
        if not all(get(k) for k in ("CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN")):
            continue
        yield account, base.get_access_token(get("CLIENT_ID"), get("CLIENT_SECRET"), get("REFRESH_TOKEN")), get("PRIVACY_STATUS", "public") or "public"


def _scheduled_hour():
    return max(0, min(23, int(os.getenv("YOUTUBE_DAILY_LIVE_SCHEDULE_HOUR", "21"))))


def _find_call(token, marker):
    api = base.live.API
    payload = base.live._request("GET", f"{api}/channels", token=token,
        params={"part": "contentDetails", "mine": "true"})
    for channel in payload.get("items", []):
        playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
        page = None
        # A chamada pertence ao dia atual. Inspeciona até 250 uploads recentes.
        for _ in range(5):
            params = {"part": "snippet", "playlistId": playlist, "maxResults": 50}
            if page:
                params["pageToken"] = page
            result = base.live._request("GET", f"{api}/playlistItems", token=token, params=params)
            for item in result.get("items", []):
                sn = item.get("snippet", {})
                if marker in sn.get("description", ""):
                    return sn.get("resourceId", {}).get("videoId", "")
            ids = [item.get("snippet", {}).get("resourceId", {}).get("videoId", "") for item in result.get("items", [])]
            ids = [vid for vid in ids if vid]
            if ids:
                details = base.live._request("GET", f"{api}/videos", token=token, params={"part": "snippet", "id": ",".join(ids)})
                for item in details.get("items", []):
                    if marker in item.get("snippet", {}).get("tags", []):
                        return item["id"]
            page = result.get("nextPageToken")
            if not page:
                break
    return ""


def _render_call(date, targets, prize, hour):
    directory = Path("output")
    directory.mkdir(exist_ok=True)
    cover = Path(gerar_capa_live(date, targets, prize_highlight=prize or {}))
    output = directory / ("chamada_" + date.replace("/", "-") + "_v34.mp4")
    names = "; ".join(f"{display}, concurso {contest}" for _, display, contest in targets)
    speech = (f"Olá! Portal Simon Sports. Hoje, {date}, temos os seguintes concursos previstos: "
              f"{names}. Acompanhe os resultados no nosso canal. "
              "Inscreva-se, compartilhe e ative as notificações. "
              "Confira também os resultados completos no Portal Simon Sports.")
    # V41: narração pt-BR aprovada, sem vinheta nem música inicial.
    import subprocess
    import sys
    with tempfile.TemporaryDirectory(prefix="chamada-v41-") as folder:
        temp = Path(folder)
        with Image.open(cover) as source:
            frame = ImageOps.pad(source.convert("RGB"), (1920, 1080), color=(0, 18, 44))
        speech_audio = temp / "speech.mp3"
        audio = temp / "audio.wav"
        subprocess.run([sys.executable, "-m", "edge_tts", "--voice", "pt-BR-FranciscaNeural",
            "--text", speech, "--write-media", str(speech_audio)], check=True, timeout=180)
        length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(speech_audio)], text=True))
        if length < 5:
            raise RuntimeError("Narração ausente ou incompleta")
        duration = length + 18.0
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(speech_audio),
            "-af", "adelay=10000:all=1,apad", "-t", str(duration), "-ar", "44100",
            "-ac", "2", str(audio)], check=True)
        video._write_concat_video([(frame, duration)], audio, output, duration, temp)
    return str(output), str(cover)


def _ensure_call(date, targets, prize, cofre_get, cofre_cache, timezone):
    marker = "PSS_CHAMADA_V34_" + date.replace("/", "")
    hour = _scheduled_hour()
    now = base.queue._now_in_timezone(timezone)
    if now.hour < 7 or now.hour >= hour:
        return
    package = None
    for account, token, privacy in _credentials(cofre_get, cofre_cache):
        try:
            if _find_call(token, marker):
                continue
            broadcasts = _broadcasts(token, date)
            live_url = next((base.build_watch_url(b["id"]) for b in broadcasts
                if b.get("status", {}).get("lifeCycleStatus") not in ("complete", "revoked")), "")
            if package is None:
                package = _render_call(date, targets, prize, hour)
            description = "\n".join([f"Concursos previstos para {date}:", *[
                f"{display} — concurso {contest}" for _, display, contest in targets],
                "", "Inscreva-se e ative as notificações.",
                f"Transmissão programada: {hour:02d}h (Brasília).",
                live_url, "", RESULTS_URL, "", marker])
            vid = base.live.upload_video(access_token=token, video_path=package[0],
                title=f"Hoje tem sorteio! Loterias Caixa | {date} | Portal SimonSports",
                description=description, tags=["Loterias Caixa", "Portal SimonSports"],
                category_id="24", privacy_status=privacy)
            base.live.upload_thumbnail(token, vid, package[1])
            base.queue._log(f"[{account}] Chamada narrada publicada: {base.build_watch_url(vid)}")
        except Exception as error:
            base.queue._log(f"[{account}] Chamada narrada falhou: {type(error).__name__}")


def _transmit_narrated_call(date, targets, prize, cofre_get, cofre_cache):
    """V41: transmite a chamada no broadcast já existente, sem criar outro."""
    package = None
    import time
    import subprocess
    for account, token, _privacy in _credentials(cofre_get, cofre_cache):
        for item in _broadcasts(token, date):
            state = item.get("status", {}).get("lifeCycleStatus", "")
            if state not in ("created", "ready", "testing"):
                continue
            vid = item["id"]
            try:
                stream_id = item.get("contentDetails", {}).get("boundStreamId")
                if not stream_id:
                    stream_id = base.live._create_stream(token, date)["id"]
                    base.live._bind(token, vid, stream_id)
                if package is None:
                    package = _render_call(date, targets, prize, _scheduled_hour())
                stream = base.live._stream_details(token, stream_id)
                process = base.live._start_ffmpeg(package[0], base.live._rtmp_target(stream))
                try:
                    base.live._wait_stream_active(token, stream_id, timeout_seconds=45)
                    base.live._transition(token, vid, "live")
                    if process.wait(timeout=300) != 0:
                        raise RuntimeError("FFmpeg falhou")
                    time.sleep(3)
                    base.live._transition(token, vid, "complete")
                    base.queue._log(f"V41 chamada narrada concluída no mesmo URL: {base.build_watch_url(vid)}")
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
            except Exception as exc:
                base.queue._log(f"V41 chamada narrada pendente: {type(exc).__name__}")


def _existing_live_state(date, cofre_get, cofre_cache):
    active, completed = [], []
    for account, token, _privacy in _credentials(cofre_get, cofre_cache):
        for item in _broadcasts(token, date):
            state = item.get("status", {}).get("lifeCycleStatus", "")
            if state == "complete":
                completed.append(base.build_watch_url(item["id"]))
            elif state != "revoked":
                active.append(base.build_watch_url(item["id"]))
    return active, completed


_original_pending_dates = base._pending_dates


def _pending_dates_recent_only(api_spreadsheet, today: str):
    """Recupera pendências dos últimos 7 dias sem permitir que elas bloqueiem o dia atual."""
    dates = _original_pending_dates(api_spreadsheet, today)
    today_dt = base._date_obj(today)
    if not today_dt:
        return dates
    cutoff = today_dt - timedelta(days=7)
    filtered = []
    for date in dates:
        dt = base._date_obj(date)
        if dt and dt >= cutoff:
            filtered.append(date)
        else:
            base.queue._log(f"{date}: pendência com mais de 7 dias mantida apenas para auditoria.")
    return filtered



def _clean_public_video(token, vid, marker=""):
    """Migra identificadores antigos para tags e corrige URL sem reenviar vídeo."""
    from youtube_description_link_fix_v32 import _fix_description
    from youtube_upload import sanitize_youtube_tags
    import re
    api = base.live.API
    response = base.live._request("GET", f"{api}/videos", token=token, params={"part": "snippet", "id": vid})
    for item in response.get("items", []):
        original = item.get("snippet", {})
        description = original.get("description", "")
        internal = re.findall(r"(?m)^\s*(PSS_(?:RESULTADO|CHAMADA)_[A-Za-z0-9_]+)\s*$", description)
        tags = sanitize_youtube_tags(list(dict.fromkeys(([marker] if marker else []) + internal + original.get("tags", []))))
        cleaned = _fix_description(description)
        if cleaned == description and tags == original.get("tags", []):
            continue
        snippet = {k: original[k] for k in ("title", "categoryId", "defaultLanguage", "defaultAudioLanguage") if k in original}
        snippet.update({"description": cleaned, "tags": tags})
        base.live._request("PUT", f"{api}/videos", token=token, params={"part": "snippet"}, json_body={"id": vid, "snippet": snippet})
        confirmed = base.live._request("GET", f"{api}/videos", token=token, params={"part": "snippet", "id": vid})
        if not any(RESULTS_URL in x.get("snippet", {}).get("description", "").splitlines() for x in confirmed.get("items", [])):
            raise RuntimeError("V46: URL integral não confirmada pelo YouTube")
        base.queue._log(f"V46 descrição corrigida e confirmada sem reenviar: {vid} | {RESULTS_URL}")


def _repair_recent_descriptions(cofre_get, cofre_cache):
    """V46: read actual video snippets, repair links without uploading again."""
    import re
    for account, token, _privacy in _credentials(cofre_get, cofre_cache):
        try:
            api = base.live.API
            channels = base.live._request("GET", f"{api}/channels", token=token, params={"part": "contentDetails", "mine": "true"})
            for channel in channels.get("items", []):
                playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
                page = None
                for _ in range(3):
                    params = {"part": "snippet", "playlistId": playlist, "maxResults": 50}
                    if page:
                        params["pageToken"] = page
                    result = base.live._request("GET", f"{api}/playlistItems", token=token, params=params)
                    ids = [item.get("snippet", {}).get("resourceId", {}).get("videoId", "") for item in result.get("items", [])]
                    ids = [vid for vid in ids if vid]
                    if ids:
                        details = base.live._request("GET", f"{api}/videos", token=token, params={"part": "snippet", "id": ",".join(ids)})
                        for item in details.get("items", []):
                            sn = item.get("snippet", {})
                            desc, title = sn.get("description", ""), sn.get("title", "")
                            tags = sn.get("tags", [])
                            is_lottery = any(str(t).startswith(("PSS_RESULTADO_", "PSS_CHAMADA_")) for t in tags) or bool(re.search(r"(?i)loterias? caixa|lotof[aá]cil|mega[- ]sena|timemania|dia de sorte|dupla sena|lotomania|super sete|milion[aá]ria|loteria federal|\bquina\b|\bloteca\b", title))
                            if not is_lottery:
                                continue
                            vid = item["id"]
                            broken = any("portalsimo" in line.lower() and ("..." in line or "…" in line or (RESULTS_URL not in line and ("outros resultados" in line.lower() or "/search/label/loterias" in line.lower()))) for line in desc.splitlines())
                            try:
                                if broken or RESULTS_URL not in desc.splitlines() or re.search(r"(?m)^\s*PSS_(?:RESULTADO|CHAMADA)_", desc):
                                    _clean_public_video(token, vid)
                                else:
                                    base.queue._log(f"V46 descrição API confirmada: {vid} | {RESULTS_URL}")
                            except Exception as exc:
                                base.queue._log(f"V46 descrição pendente {vid}: {type(exc).__name__}")
                    page = result.get("nextPageToken")
                    if not page:
                        break
        except Exception as exc:
            base.queue._log(f"V46 revisão indisponível: {type(exc).__name__}")


def _wait_for_video_confirmation(token, ids, privacy):
    """Aguarda o processamento dos mesmos IDs, sem repetir uploads."""
    import time
    for delay in (0, 5, 10, 15, 20, 20):
        if delay:
            time.sleep(delay)
        checked = base.live._request("GET", f"{base.live.API}/videos", token=token,
            params={"part": "status,snippet", "id": ",".join(ids)})
        for item in checked.get("items", []):
            if item.get("status", {}).get("uploadStatus") in ("failed", "rejected", "deleted"):
                raise RuntimeError(f"YouTube recusou o processamento do vídeo {item['id']}.")
        confirmed = {item["id"] for item in checked.get("items", [])
            if item.get("status", {}).get("uploadStatus") == "processed"
            and item.get("status", {}).get("privacyStatus") == privacy
            and RESULTS_URL in item.get("snippet", {}).get("description", "").splitlines()}
        if set(ids).issubset(confirmed):
            return True
    return False


def _publish_regular_results(date, rows, worksheet, daily_index, cofre_get, cofre_cache, config, *, consolidated=False, recovery=False):
    """V39: vídeo normal e Short têm identificadores independentes da transmissão."""
    q = base.queue
    if getattr(_publish_regular_results, 'upload_limited', False):
        q._log('V50: limite de upload do YouTube; pendências preservadas para próxima execução.')
        return 0
    results = [data for _, data in rows]
    if config.dry_run:
        q._log(f"PREVISÃO V39: vídeo normal de resultados {date}, sem upload.")
        return 0
    # Não confundir o replay ou a chamada antecipada com um upload de resultados.
    markers = [str(worksheet.cell(n, daily_index + 1).value or "") for n, _ in rows]
    import re
    import hashlib
    signature = hashlib.sha256("|".join(sorted(
        f"{q._lottery_key(d.get('loteria'))}:{d.get('concurso')}" for d in results
    )).encode()).hexdigest()[:16]
    # Federal 6120: substituir o conteúdo visual incorreto, sem reutilizar o upload antigo.
    federal_repair = date == "25/11/2026" and any(
        "federal" in str(d.get("loteria", "")).lower()
        and base.cal._contest_key(d.get("concurso")) == "6120" for d in results)
    prefix = ("PSS_RESULTADO_V42_" if federal_repair else "PSS_RESULTADO_V39_") + date.replace("/", "") + "_" + signature
    if consolidated:
        prefix = "PSS_RESULTADO_V44_CONSOLIDADO_" + date.replace("/", "") + "_" + signature
    package = None
    done = []
    need_short = not consolidated or recovery
    for account, token, privacy in _credentials(cofre_get, cofre_cache):
        try:
            normal = _find_call(token, prefix + "_NORMAL")
            short = _find_call(token, prefix + "_SHORT") if need_short else ""
            # Reutiliza URLs históricas somente se o vídeo pertence ao canal,
            # tem conteúdo de resultados na descrição e não é replay nem chamada.
            # Tags por concurso/formato sao a chave; nao reutilizar consolidado como individual.
            for mark in (markers if not consolidated and not federal_repair else []):
                for kind, vid in re.findall(r"(Completo|Short):\s*https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]+)", mark):
                    if (kind == "Completo" and normal) or (kind == "Short" and (short or not need_short)):
                        continue
                    payload = base.live._request("GET", f"{base.live.API}/videos", token=token,
                        params={"part": "snippet,status", "id": vid})
                    channel = base.live._request("GET", f"{base.live.API}/channels", token=token,
                        params={"part": "id", "mine": "true"})
                    mine = {item["id"] for item in channel.get("items", [])}
                    for item in payload.get("items", []):
                        sn = item.get("snippet", {})
                        desc = sn.get("description", "")
                        if sn.get("channelId") not in mine or date not in desc:
                            continue
                        if "PSS_CHAMADA_" in desc or base.live.LIVE_MARKER in desc:
                            continue
                        if not all(q._compact_result(d) in desc for d in results):
                            continue
                        if item.get("status", {}).get("uploadStatus") not in ("processed", "uploaded"):
                            continue
                        if kind == "Completo" and "V22 LIVE" not in mark.upper():
                            normal = vid
                        elif kind == "Short" and need_short:
                            short = vid
            # V48: exact historical title match prevents new uploads when old tags
            # differ or were removed. Never reuse calls, live replays or other contests.
            if not consolidated and not federal_repair and (not normal or not short):
                lottery = q._display_lottery(results[0].get("loteria"))
                contest = base.cal._contest_key(results[0].get("concurso"))
                expected = q._normalize(f"Resultado {lottery} {contest}")
                api = base.live.API
                channels = base.live._request("GET", f"{api}/channels", token=token,
                    params={"part":"contentDetails","mine":"true"})
                for channel in channels.get("items", []):
                    playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
                    page = None
                    for _ in range(10):
                        params = {"part":"snippet","playlistId":playlist,"maxResults":50}
                        if page:
                            params["pageToken"] = page
                        response = base.live._request("GET", f"{api}/playlistItems", token=token, params=params)
                        ids = [x.get("snippet", {}).get("resourceId", {}).get("videoId") for x in response.get("items", [])]
                        ids = [x for x in ids if x]
                        if ids:
                            details = base.live._request("GET", f"{api}/videos", token=token,
                                params={"part":"snippet,status,contentDetails,liveStreamingDetails","id":",".join(ids)})
                            for item in details.get("items", []):
                                sn = item.get("snippet", {})
                                title = sn.get("title", "")
                                desc = sn.get("description", "")
                                # Require the exact contest token boundary, date and result data.
                                if not re.match(r"^" + re.escape(expected) + r"(?![0-9])", q._normalize(title)):
                                    continue
                                if date not in title and date not in desc:
                                    continue
                                if item.get("liveStreamingDetails") or base.live.LIVE_MARKER in desc or "PSS_CHAMADA_" in desc:
                                    continue
                                if not all(q._compact_result(d) in desc for d in results):
                                    continue
                                if item.get("status", {}).get("uploadStatus") not in ("processed","uploaded"):
                                    continue
                                tags = sn.get("tags", [])
                                is_short = "#shorts" in title.lower() or any(str(t).endswith("_SHORT") for t in tags)
                                is_normal = any(str(t).endswith("_NORMAL") for t in tags) or ("#shorts" not in title.lower() and not is_short)
                                if is_short and not short:
                                    short = item["id"]
                                elif is_normal and not normal:
                                    normal = item["id"]
                        page = response.get("nextPageToken")
                        if (normal and short) or not page:
                            break
                q._log(f"V48 deduplicação histórica {date} {lottery} {contest}: normal={normal} short={short}")
            if not normal or (need_short and not short):
                if package is None:
                    package = video.gerar_pacote_diario(results, output_dir="output", gerar_short=need_short)
                for kind in ("NORMAL", "SHORT"):
                    if (kind == "NORMAL" and normal) or (kind == "SHORT" and (short or not need_short)):
                        continue
                    meta = q._metadata(results, "completo" if kind == "NORMAL" else "short")
                    from youtube_description_link_fix_v32 import _fix_description
                    if consolidated:
                        meta["title"] = (f"Resultados das Loterias Caixa — {date}" + (" #Shorts" if kind == "SHORT" else "")) if recovery else f"Resultados de Todas as Loterias Caixa | {date}"
                    else:
                        lottery = q._display_lottery(results[0].get("loteria"))
                        contest = base.cal._contest_key(results[0].get("concurso"))
                        meta["title"] = f"Resultado {lottery} {contest} | {date}" + (" #Shorts" if kind == "SHORT" else "")
                    sources = sorted({str(d.get("fonte","")) for d in results if d.get("fonte")})
                    desc = _fix_description(meta["description"] + ("\n\nFontes dos resultados:\n" + "\n".join(sources) if sources else ""))
                    vid = base.live.upload_video(access_token=token,
                        video_path=package["completo" if kind == "NORMAL" else "short"],
                        title=meta["title"], description=desc, tags=[prefix + "_" + kind, *meta["tags"]],
                        category_id=base._cofre_get_safe(cofre_get, "YOUTUBE", "CATEGORY_ID", conta=account, default="24") or "24",
                        privacy_status=privacy)
                    if kind == "NORMAL":
                        normal = vid
                        try:
                            base.live.upload_thumbnail(token, vid, package["poster"])
                        except Exception as exc:
                            q._log(f"[{account}] Capa do vídeo normal pendente: {type(exc).__name__}")
                    else:
                        short = vid
            if normal and (short or not need_short):
                for vid, marker in ((normal, prefix + "_NORMAL"), (short, prefix + "_SHORT")):
                    if vid:
                        try:
                            _clean_public_video(token, vid, marker)
                        except Exception as exc:
                            q._log(f"[{account}] V40 limpeza pendente: {type(exc).__name__}")
                ids = [vid for vid in (normal, short) if vid]
                if not _wait_for_video_confirmation(token, ids, privacy):
                    q._log(f"V50 processamento ou descrição pendente: {ids}; sem marcar como publicado.")
                    continue
                done.append((normal, short))
                q._log(f"[{account}] V39 normal={base.build_watch_url(normal)} short={base.build_watch_url(short) if short else 'não necessário'}")
        except Exception as exc:
            q._log(f"[{account}] V39 publicação independente pendente: {type(exc).__name__}: {exc}")
            _publish_regular_results.failures = getattr(_publish_regular_results, "failures", []) + [
                f"{date}/{account}: {type(exc).__name__}: {exc}"]
            if 'uploadLimitExceeded' in str(exc) or 'quotaExceeded' in str(exc):
                _publish_regular_results.upload_limited = True
                return 0
    accounts = base.listar_contas_youtube(cofre_cache)
    if not done or len(done) != len(accounts):
        return 0
    normal, short = done[0]
    mark = f"Publicado YOUTUBE DIÁRIO V19 V39 | Completo: {base.build_watch_url(normal)}"
    mark += f" | Short: {base.build_watch_url(short)}" if short else " | Short: não necessário"
    if recovery:
        mark = mark.replace("V39", "V52 CONSOLIDADO ATRASADOS")
        # Uma única atualização dos marcadores, depois dos dois formatos confirmados.
        from gspread.utils import rowcol_to_a1
        worksheet.batch_update([{"range": rowcol_to_a1(n, daily_index + 1), "values": [[mark]]} for n, _ in rows])
    elif not consolidated:
        q._mark_rows(worksheet, [n for n, _ in rows], daily_index, mark)
    q._log(f"V44 {'CONSOLIDADO' if consolidated else 'INDIVIDUAL'} {date}: {base.build_watch_url(normal)}")
    return 1


def _all_result_rows(values, headers, date, targets):
    wanted = {(k, str(n)) for k, _, n in targets}
    found = {}
    for n, row in enumerate(values[1:], start=2):
        try:
            data = base.queue._row_data(row, headers)
        except Exception:
            continue
        pair = (base.queue._lottery_key(data.get("loteria")), base.cal._contest_key(data.get("concurso")))
        if str(data.get("data") or "").strip() == date and pair in wanted:
            found[pair] = (n, data)
    missing = [display for k, display, contest in targets if (k, str(contest)) not in found]
    return [found[(k, str(contest))] for k, _, contest in targets if (k, str(contest)) in found], missing



# V50: fontes já autorizadas; não confundir resultado incompleto com confirmado.
_DISPLAY_BY_SLUG = {"quina":"Quina","lotofacil":"Lotofácil","diadesorte":"Dia de Sorte",
    "megasena":"Mega-Sena","timemania":"Timemania","duplasena":"Dupla Sena",
    "supersete":"Super Sete","lotomania":"Lotomania","maismilionaria":"+Milionária",
    "federal":"Loteria Federal"}


def _validated_result(payload, slug, display, contest, date, source):
    import re
    from urllib.parse import urlparse
    f = base.caixa_fallback
    if not isinstance(payload, dict) or str(payload.get("numero")) != str(contest) or payload.get("dataApuracao") != date:
        return None
    host = (urlparse(source).hostname or "").lower()
    if host == "servicebus2.caixa.gov.br":
        if source != f"{f.BASE_URL}/{slug}/{contest}" or payload.get("resultadoProvisorio"):
            return None
        rank = 0
    elif host == "caixa-loterias-proxy.portalsimonsports.workers.dev":
        if payload.get("resultadoProvisorio") or payload.get("fonteAlternativa"):
            return None
        rank = 0
    elif host in ("lotogestao.com.br", "www.lotogestao.com.br"):
        rank = 2 if slug == "supersete" else 1
    elif host in ("numeromania.com.br", "www.numeromania.com.br"):
        rank = 1 if slug == "supersete" else 2
    else:
        return None
    if slug == "loteca":
        if rank != 0:
            return None
        games = payload.get("listaResultadoEquipeEsportiva") or []
        if len(games) != 14:
            return None
        try:
            ordered = sorted(games, key=lambda g: int(g["nuSequencial"]))
            if [int(g["nuSequencial"]) for g in ordered] != list(range(1, 15)):
                return None
            parts = []
            for g in ordered:
                if str(g["nuConcurso"]) != str(contest) or not g["nomeEquipeUm"] or not g["nomeEquipeDois"]:
                    return None
                home, away = g["nuGolEquipeUm"], g["nuGolEquipeDois"]
                if type(home) is not int or type(away) is not int or min(home, away) < 0:
                    return None
                parts.append(f"{home} {g['nomeEquipeUm']} X {g['nomeEquipeDois']} {away}")
            numbers = " | ".join(parts)
        except (KeyError, TypeError, ValueError):
            return None
        return {"loteria":"Loteca","concurso":str(contest),"data":date,"numeros":numbers,"fonte":source,"rank":rank}
    counts = {"quina":5,"lotofacil":15,"diadesorte":7,"megasena":6,"timemania":7,"duplasena":6,"supersete":7,"lotomania":20,"maismilionaria":6,"federal":5}
    nums = payload.get("listaDezenas") or []
    max_digits = 6 if slug == "federal" else 2
    if slug not in counts or len(nums) != counts[slug] or not all(re.fullmatch(r"\d{1," + str(max_digits) + r"}", str(n)) for n in nums):
        return None
    limits = {"quina":(1,80),"lotofacil":(1,25),"diadesorte":(1,31),"megasena":(1,60),
        "timemania":(1,80),"duplasena":(1,50),"supersete":(0,9),"lotomania":(0,99),"maismilionaria":(1,50)}
    if slug in limits:
        lo, hi = limits[slug]
        digits = [int(n) for n in nums]
        if any(n < lo or n > hi for n in digits) or (slug != "supersete" and len(set(digits)) != len(digits)):
            return None
    if slug == "duplasena":
        second = payload.get("listaDezenasSegundoSorteio") or []
        if len(second) != 6 or not all(re.fullmatch(r"\d{1,2}", str(n)) and 1 <= int(n) <= 50 for n in second) or len(set(map(int, second))) != 6:
            return None
    if slug in ("diadesorte", "timemania") and not str(payload.get("nomeTimeCoracaoMesSorte") or "").strip("\x00 "):
        return None
    if slug == "maismilionaria":
        trevos = payload.get("trevosSorteados") or payload.get("listaTrevos") or []
        if len(trevos) != 2 or not all(re.fullmatch(r"\d{1,2}", str(n)) and 1 <= int(n) <= 6 for n in trevos) or len(set(map(int, trevos))) != 2:
            return None
    numbers = f._extract_numbers(payload, slug)
    if slug == "federal":
        numbers = " | ".join(str(n).zfill(5) for n in nums)
    if not numbers:
        return None
    return {"loteria":display,"concurso":str(contest),"data":date,"numeros":numbers,"fonte":source,"rank":rank}


def _history_snapshot(api_spreadsheet, dates):
    """Duas leituras em lote, em vez de 4 leituras por concurso."""
    import json
    f = base.caixa_fallback
    wanted = set(dates)
    tabs = {ws.title for ws in api_spreadsheet.worksheets()}
    names = {slug: f"API_HIST_{slug.upper()}_RESUMO" for slug in (set(f.SLUGS.values()) | {"loteca"})
             if f"API_HIST_{slug.upper()}_RESUMO" in tabs}
    if not names:
        return {}
    indexes = api_spreadsheet.values_batch_get([f"'{tab}'!A:B" for tab in names.values()])
    ranges, keys = [], []
    for slug, block in zip(names, indexes.get("valueRanges", [])):
        for rownum, row in enumerate(block.get("values", [])[1:], 2):
            if len(row) >= 2 and str(row[1]).strip() in wanted:
                ranges.append(f"'{names[slug]}'!A{rownum}:AZ{rownum}")
                keys.append((slug, str(row[0]).strip(), str(row[1]).strip()))
    if not ranges:
        return {}
    headers = api_spreadsheet.values_batch_get([f"'{tab}'!A1:AZ1" for tab in names.values()])
    headers_by_slug = {slug: block.get("values", [[]])[0] for slug, block in zip(names, headers.get("valueRanges", []))}
    snapshot = {}
    # Limit URL length and keep API calls bounded.
    for offset in range(0, len(ranges), 30):
        data = api_spreadsheet.values_batch_get(ranges[offset:offset+30])
        for (slug, contest, date), block in zip(keys[offset:offset+30], data.get("valueRanges", [])):
            try:
                record = dict(zip(headers_by_slug[slug], block.get("values", [[]])[0]))
                payload = json.loads(record["json_extra"])
                result = _validated_result(payload, slug, slug, contest, date, record["url_fonte"])
                if result:
                    old = snapshot.get((slug, contest, date))
                    if old is None or result["rank"] < old["rank"]:
                        snapshot[(slug, contest, date)] = result
            except (ValueError, KeyError, TypeError, IndexError):
                continue
    return snapshot


def _request_caixa_json(url):
    """Duas bibliotecas HTTP, mesma URL oficial e mesma validação do resultado."""
    import json
    import requests
    from urllib.request import Request, urlopen
    headers = {"Accept": "application/json", "User-Agent": "PortalSimonSports/1.0"}
    try:
        response = requests.get(url, headers=headers, timeout=(4, 12))
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", "rede/JSON")
        base.queue._log(f"V54 consulta {url}: requests HTTP {status}; tentando urllib")
    with urlopen(Request(url, headers=headers), timeout=16) as response:
        return json.load(response)


def _latest_caixa_snapshot(today, dates):
    """Consulta direta ao proxy CAIXA, independentemente do calendário desatualizado."""
    from concurrent.futures import ThreadPoolExecutor
    f = base.caixa_fallback
    calendar_rows = {}
    _latest_caixa_snapshot.calendar = []
    proxy = os.getenv("YOUTUBE_CAIXA_PROXY_URL", "https://caixa-loterias-proxy.portalsimonsports.workers.dev/api").rstrip("/")
    def fetch(slug):
        for root in (f.BASE_URL, proxy):
            try:
                payload = _request_caixa_json(f"{root}/{slug}")
                if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
                    payload = payload["data"]
                contest = str(payload.get("numero") or "")
                date = str(payload.get("dataApuracao") or "")
                if not contest.isdigit():
                    continue
                result = _validated_result(payload, slug, _DISPLAY_BY_SLUG[slug], contest, date, f"{root}/{slug}/{contest}")
                if result:
                    # Mesmo antes do sorteio de hoje, a resposta de ontem informa
                    # concurso/data seguintes. Não descartar essa agenda junto do resultado.
                    nxt = str(payload.get("numeroConcursoProximo") or "")
                    nxt_date = str(payload.get("dataProximoConcurso") or "")
                    if (nxt.isdigit() and int(nxt) > int(contest)
                            and base._date_obj(nxt_date)
                            and base._date_obj(nxt_date) >= base._date_obj(today)):
                        calendar_rows[slug] = [_DISPLAY_BY_SLUG[slug], contest, date,
                            nxt, nxt_date, "PROGRAMADO", today]
                if date not in dates:
                    continue
                if result and date == today:
                    return result
                if result:
                    previous = result
            except Exception as exc:
                base.queue._log(f"V54 {slug} {root}: {type(exc).__name__}: {exc}")
        return locals().get("previous")
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = [result for result in pool.map(fetch, sorted(set(f.SLUGS.values()))) if result]
    _latest_caixa_snapshot.calendar = [
        ["loteria", "ultimoConcurso", "dataUltimoConcurso", "proximoConcurso",
         "dataProximoConcurso", "statusCalendario", "atualizadoEm"],
        *[calendar_rows[slug] for slug in sorted(calendar_rows)],
    ]
    return results


def _fetch_exact_caixa(key, display, contest, date):
    f = base.caixa_fallback
    slug = "loteca" if key == "loteca" else f._slug(key, display)
    if not slug:
        return None
    proxy = os.getenv("YOUTUBE_CAIXA_PROXY_URL", "https://caixa-loterias-proxy.portalsimonsports.workers.dev/api").rstrip("/")
    for root in (f.BASE_URL, proxy):
        url = f"{root}/{slug}/{contest}"
        try:
            payload = _request_caixa_json(url)
            if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
                payload = payload["data"]
            result = _validated_result(payload, slug, display, contest, date, url)
            if result:
                return result
        except Exception as exc:
            base.queue._log(f"V54 CAIXA {display} {contest}: {type(exc).__name__}: {exc}")
    return None


def _fetch_lotogestao(slug, contest=None, expected_date=None):
    import requests
    from datetime import date as date_type
    slug_url = {"megasena":"mega-sena","duplasena":"dupla-sena","diadesorte":"dia-de-sorte",
                "supersete":"super-sete","maismilionaria":"mais-milionaria"}.get(slug, slug)
    url = f"https://lotogestao.com.br/v1/{slug_url}/" + (f"concurso/{contest}" if contest else "ultimo")
    try:
        response = requests.get(url, timeout=(4,8))
        response.raise_for_status()
        data = response.json()
        if data.get("status") != "published" or "caixa" not in str(data.get("source","")).lower():
            return None
        number = str(data["number"])
        date = date_type.fromisoformat(data["draw_date"]).strftime("%d/%m/%Y")
        if (contest and number != str(contest)) or (expected_date and date != expected_date):
            return None
        groups = {}
        for item in data["numbers"]:
            groups.setdefault(int(item["draw_index"]), []).append((int(item["position"]), str(item["value_text"])))
        nums = lambda ix: [n for _, n in sorted(groups.get(ix, []))]
        payload = {"numero":number,"dataApuracao":date,"listaDezenas":nums(1),"listaDezenasSegundoSorteio":nums(2)}
        # Modalidades com extra obrigatório só passam se o formato também puder ser validado.
        return _validated_result(payload, slug, _DISPLAY_BY_SLUG[slug], number, date, url)
    except Exception as exc:
        base.queue._log(f"V50 LotoGestão {slug}: {type(exc).__name__}")
        return None


def _history_result(snapshot, key, display, contest, date):
    slug = "loteca" if key == "loteca" else base.caixa_fallback._slug(key, display)
    result = snapshot.get((slug, str(contest), date))
    return dict(result, loteria=display) if result else None


def _process_date_decoupled(
    date: str,
    *,
    today: str,
    config,
    worksheet,
    values,
    api_spreadsheet,
    calendar_values,
    history_values,
    cofre_get,
    cofre_cache,
    current_cycle=False,
) -> int:
    """Live é somente chamada; resultados usam o publicador normal e independente."""
    is_today = date == today
    if not is_today and not current_cycle and not base.cal.recovery_day_confirmed(calendar_values, today, values, history_values):
        return 0
    # V47: discover contests from both calendar and source rows; official
    # verification below remains mandatory before any result upload.
    targets_by_pair = {}
    for item in base.cal.targets_for_date(calendar_values, date) + base._last_result_targets(calendar_values, date):
        targets_by_pair[(item[0], str(item[2]))] = item
    headers = list(values[0])
    for line in values[1:]:
        try:
            data = base.queue._row_data(line, headers)
            if str(data.get("data") or "").strip() != date:
                continue
            key = base.queue._lottery_key(data.get("loteria"))
            contest = base.cal._contest_key(data.get("concurso"))
            if not key or not contest or (key == "loteca" and is_today) or (key != "loteca" and not base.caixa_fallback._slug(key, str(data.get("loteria") or ""))):
                continue
            targets_by_pair.setdefault((key, contest), (key, base.queue._display_lottery(data.get("loteria")), contest))
        except Exception:
            continue
    for (slug, contest, result_date), result in list(history_values.items()):
        if result_date == date:
            if slug == "loteca" and is_today:
                continue
            display = "Loteca" if slug == "loteca" else _DISPLAY_BY_SLUG[slug]
            key = base.queue._lottery_key(display)
            if slug == "loteca" or base.caixa_fallback._slug(key, display) == slug:
                targets_by_pair.setdefault((key, contest), (key, display, contest))
    targets = list(targets_by_pair.values())
    if not targets:
        if is_today and not config.dry_run and not base.cal.recovery_day_confirmed(calendar_values, today, values, history_values):
            raise RuntimeError(f"V54 {date}: calendário sem concursos e sem confirmação de dia livre; descoberta indisponível")
        base.queue._log(f"V54 {date}: nenhum concurso identificado; pendências preservadas.")
        return 0

    prize_highlight = base.cal.largest_prize_for_date(calendar_values, date, targets) if is_today else {}

    headers = list(values[0])
    daily_column = os.getenv("PUBLICADO_YT_DIARIO_COL", base.queue.DAILY_COLUMN_DEFAULT)
    daily_index = base.queue._ensure_column(worksheet, headers, daily_column)
    rows, missing_rows = _all_result_rows(values, headers, date, targets)
    official_cache = {}
    changed = False
    f = base.caixa_fallback
    existing = {(base.queue._lottery_key(d.get("loteria")), base.cal._contest_key(d.get("concurso"))): n for n,d in rows}
    from concurrent.futures import ThreadPoolExecutor
    needs_caixa = [(key, display, str(contest), date) for key, display, contest in targets
        if not config.dry_run
        and (not _history_result(history_values, key, display, str(contest), date)
             or _history_result(history_values, key, display, str(contest), date)["rank"] != 0)]
    if needs_caixa:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for request, official in zip(needs_caixa, pool.map(lambda t: _fetch_exact_caixa(*t), needs_caixa)):
                if official:
                    key, display, contest, result_date = request
                    history_values[("loteca" if key == "loteca" else f._slug(key, display), contest, result_date)] = official
    needs_lotogestao = []
    for key, display, contest in targets:
        slug = f._slug(key, display)
        current = _history_result(history_values, key, display, str(contest), date)
        if not config.dry_run and slug and (current is None or current["rank"] > 1):
            # Super Sete: NúmeroMania precede LotoGestão, conforme regra aprovada.
            needs_lotogestao.append((slug, str(contest), date))
    if needs_lotogestao:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for request, result in zip(needs_lotogestao, pool.map(lambda t: _fetch_lotogestao(*t), needs_lotogestao)):
                if result and (request not in history_values or result["rank"] < history_values[request]["rank"]):
                    history_values[request] = result
    for key, display, contest in targets:
        pair = (key, str(contest))
        if config.dry_run:
            continue
        official = _history_result(history_values, key, display, str(contest), date)
        if official is None:
            base.queue._log(f"V50 aguardando resultado validado {display} {contest} {date}")
        if not official or official.get("data") != date or not official.get("numeros"):
            continue
        official_cache[pair] = official
        if pair not in existing:
            # Preserve existing source rows and avoid inserting duplicate contest keys.
            indices = [f._header_index(headers, *aliases) for aliases in (
                ("Produto","Loteria"), ("Concurso",), ("Data","Data Sorteio"), ("Numeros","Descricao","Resultado"))]
            if None in indices:
                raise RuntimeError("V45: colunas mínimas ausentes")
            il, ic, idate, inu = indices
            if any(base.queue._lottery_key(line[il] if il < len(line) else "") == key and base.cal._contest_key(line[ic] if ic < len(line) else "") == str(contest) for line in values[1:]):
                base.queue._log(f"V45 linha existente incompleta: {display} {contest}; sem duplicar")
                continue
            new_row = [""] * len(headers)
            new_row[il], new_row[ic], new_row[idate], new_row[inu] = display, str(contest), date, official["numeros"]
            worksheet.append_row(new_row, value_input_option="RAW")
            changed = True
    if changed:
        values = worksheet.get_all_values()
        headers = list(values[0])
        rows, missing_rows = _all_result_rows(values, headers, date, targets)

    def prepare_live():
        active_live = []
        completed_live = []
        if is_today and not config.dry_run:
            try:
                active_live, completed_live = _existing_live_state(date, cofre_get, cofre_cache)
                now = base.queue._now_in_timezone(config.timezone)
                if not active_live and not completed_live:
                    live_urls = base.live.ensure_daily_lives(
                        date,
                        targets,
                        cofre_get,
                        cofre_cache,
                        timezone=config.timezone,
                        prize_highlight=prize_highlight,
                    )
                    active_live = live_urls
                live_url = (active_live or completed_live or [""])[0]
                base._upsert_alert_status(
                    api_spreadsheet,
                    date,
                    live_url,
                    "LIVE_AGENDADA | aguardando resultados" if active_live else "SEM_LIVE_ATIVA",
                    config.timezone,
                )
                base.queue._log(f"{date}: Live/chamada independente preparada: {live_url}")
            except Exception as error:
                base.queue._log(f"{date}: chamada falhou, mas o fluxo de resultados continuará: {error}")
        # V41: a chamada ao vivo não depende da apuração.
        if not config.dry_run and is_today and base.queue._now_in_timezone(config.timezone).hour >= _scheduled_hour():
            try:
                _transmit_narrated_call(date, targets, prize_highlight, cofre_get, cofre_cache)
            except Exception as exc:
                base.queue._log(f"V41 transmissão pendente {date}: {type(exc).__name__}")

    if not rows:
        prepare_live()
        if not config.dry_run:
            base._upsert_alert_status(api_spreadsheet, date, "", "PENDENTE_RESULTADOS_V45", config.timezone)
        base.queue._log(f"{date}: aguardando resultados: " + ", ".join(missing_rows))
        return 0

    verified = []
    for row in rows:
        data = row[1]
        key = base.queue._lottery_key(data.get("loteria"))
        contest = base.cal._contest_key(data.get("concurso"))
        display = next((d for k, d, c in targets if k == key and str(c) == contest), str(data.get("loteria")))
        if config.dry_run:
            if data.get('numeros'):
                verified.append(row)
            continue
        official = official_cache.get((key, contest))
        if official:
            # Render from the verified numbers, not a stale Blogger description.
            data = dict(data)
            data["numeros"] = official["numeros"]
            data["fonte"] = official["fonte"]
            verified.append((row[0], data))
    if not verified:
        prepare_live()
        if not config.dry_run:
            base._upsert_alert_status(api_spreadsheet, date, "", "PENDENTE_RESULTADOS_V45", config.timezone)
        return 0
    complete = len(verified) == len(targets) and not missing_rows
    if not is_today:
        if not complete and not current_cycle:
            base.queue._log(f"V52 {date}: recuperação aguarda todos os resultados validados.")
            return 0
        from video_queue import _find_col
        loteca_index = _find_col(headers, [config.publicado_col])
        def already_published(n, d):
            row = values[n-1]
            if base.queue._is_daily_final_marker(row[daily_index] if daily_index < len(row) else ""):
                return True
            return (base.queue._lottery_key(d.get("loteria")) == "loteca"
                    and loteca_index is not None and loteca_index < len(row)
                    and str(row[loteca_index]).strip().lower().startswith("publicado"))
        pending_rows = [(n, d) for n, d in verified if not already_published(n, d)]
        if not pending_rows:
            return 0
        result = _publish_regular_results(date, pending_rows, worksheet, daily_index, cofre_get, cofre_cache, config,
                                          consolidated=True, recovery=True)
        if result:
            if complete:
                status = "FINALIZADO | V52 CONSOLIDADO NORMAL E SHORT"
            else:
                verified_pairs = {(base.queue._lottery_key(d.get("loteria")), str(d.get("concurso"))) for _, d in verified}
                waiting = [f"{display} {contest}" for key, display, contest in targets
                    if (key, str(contest)) not in verified_pairs]
                status = "PENDENTE_RESULTADOS | V55 publicados apenas concursos completos; faltam: " + ", ".join(waiting)
            base._upsert_alert_status(api_spreadsheet, date, "", status, config.timezone)
        return result
    # V44: cada concurso recebe normal + Short, independentemente dos demais.
    result = 0
    for row in verified:
        result += _publish_regular_results(date, [row], worksheet, daily_index, cofre_get, cofre_cache, config)
    prepare_live()
    # Consolidado possui identificador próprio e nunca sobrescreve os individuais.
    # Com um único concurso, o vídeo individual já representa o dia inteiro.
    if complete:
        if len(verified) > 1:
            summary = _publish_regular_results(date, verified, worksheet, daily_index, cofre_get, cofre_cache, config, consolidated=True)
            if summary and result == len(verified):
                base._mark_alert_final(api_spreadsheet, date, config.timezone)
            result += summary
        elif result:
            base._mark_alert_final(api_spreadsheet, date, config.timezone)
    if not config.dry_run and (not complete or result < len(verified) + (1 if len(verified) > 1 else 0)):
        base._upsert_alert_status(api_spreadsheet, date, "", "PENDENTE_PUBLICACAO_V45", config.timezone)
    return result


def processar_resumo_por_calendario_api_v28() -> int:
    """Executa chamada do dia + publicações independentes, recuperando até 7 dias sem bloqueio."""
    base._pending_dates = _pending_dates_recent_only

    config = base.queue.carregar_config()
    _publish_regular_results.failures = []
    client = base.queue._google_client()
    cofre_cache, cofre_get = base.queue._load_cofre(client, config)
    # A auditoria de descrições antigas não deve preceder a fila atual.

    main_spreadsheet = client.open_by_key(config.google_sheet_id)
    worksheet = main_spreadsheet.worksheet(config.sheet_tab)
    values = worksheet.get_all_values()
    if not values:
        raise RuntimeError("A planilha principal está vazia.")

    api_sheet_id = os.getenv("YOUTUBE_API_CALENDAR_SHEET_ID", base.cal.API_CALENDAR_SHEET_ID_DEFAULT).strip()
    api_calendar_tab = os.getenv("YOUTUBE_API_CALENDAR_TAB", base.cal.API_CALENDAR_TAB_DEFAULT).strip()
    api_history_tab = os.getenv("YOUTUBE_API_HISTORY_CONFIG_TAB", base.cal.API_HISTORY_CONFIG_TAB_DEFAULT).strip()
    api_spreadsheet = client.open_by_key(api_sheet_id)
    calendar_values = api_spreadsheet.worksheet(api_calendar_tab).get_all_values()
    # O histórico é lido em lote após definir as datas de recuperação.

    today = base.cal._today(config.timezone)
    pending = _original_pending_dates(api_spreadsheet, today)
    yesterday = (base._date_obj(today) - timedelta(days=1)).strftime("%d/%m/%Y")
    recovery_days = max(1, min(7, int(os.getenv('YOUTUBE_RECOVERY_DAYS', '7'))))
    recovery_dates = {(base._date_obj(today) - timedelta(days=n)).strftime("%d/%m/%Y") for n in range(1, recovery_days+1)}
    from video_queue import _find_col, _truthy_queue
    queue_index = _find_col(values[0], [config.enfileirado_col])
    loteca_index = _find_col(values[0], [config.publicado_col])
    daily_index = _find_col(values[0], [os.getenv("PUBLICADO_YT_DIARIO_COL", base.queue.DAILY_COLUMN_DEFAULT)])
    if queue_index is not None:
        for row in values[1:]:
            if queue_index >= len(row) or not _truthy_queue(row[queue_index]):
                continue
            if loteca_index is not None and loteca_index < len(row) and str(row[loteca_index]).strip():
                continue
            if daily_index is not None and daily_index < len(row) and base.queue._is_daily_final_marker(row[daily_index]):
                continue
            try:
                data = base.queue._row_data(row, values[0])
                if base.queue._lottery_key(data.get("loteria")) == "loteca":
                    pending.append(str(data.get("data") or ""))
            except Exception:
                pass
    previous_dates = sorted({d for d in pending if base._date_obj(d) and base._date_obj(d) < base._date_obj(today)} | recovery_dates, key=base._date_obj, reverse=True)
    allow_recovery = base.cal.recovery_day_confirmed(calendar_values, today, values)
    # A apuração/importação pode terminar depois da última execução noturna.
    # A manhã seguinte conclui esse ciclo, sempre depois da tentativa do dia atual.
    morning_catchup = base.queue._now_in_timezone(config.timezone).hour < 12
    dates = [today] + ([yesterday] if morning_catchup else [])
    if allow_recovery:
        dates += [date for date in previous_dates if date not in dates]
    if not allow_recovery:
        base.queue._log("V52: prioridade exclusiva ao dia atual; calendário não confirma dia livre.")

    try:
        history_values = _history_snapshot(api_spreadsheet, dates)
    except Exception as exc:
        base.queue._log(f'V50 histórico em lote indisponível: {type(exc).__name__}; consultar CAIXA diretamente')
        history_values = {}
    if not config.dry_run:
        for item in _latest_caixa_snapshot(today, dates):
            entry = (item['loteria'], item['concurso'], item['data'])
            history_values[entry] = item
        fresh_calendar = getattr(_latest_caixa_snapshot, "calendar", [])
        if len(fresh_calendar) > 1:
            # Agenda obtida agora tem precedência para as modalidades confirmadas.
            # Preserva as demais linhas, incluindo Loteca e estimativas de prêmio.
            headers = calendar_values[0] if calendar_values else fresh_calendar[0]
            lottery_index = base.cal._header_index(headers, "loteria")
            fresh_keys = {base.queue._lottery_key(row[0]) for row in fresh_calendar[1:]}
            merged = [list(headers)]
            for row in calendar_values[1:]:
                key = base.queue._lottery_key(base.cal._cell(row, lottery_index))
                if key not in fresh_keys:
                    merged.append(row)
            for fresh in fresh_calendar[1:]:
                record = dict(zip(fresh_calendar[0], fresh))
                key = base.queue._lottery_key(fresh[0])
                previous = next((row for row in calendar_values[1:]
                    if base.queue._lottery_key(base.cal._cell(row, lottery_index)) == key), [])
                merged.append([record.get(name, base.cal._cell(previous, i)) for i, name in enumerate(headers)])
            calendar_values = merged
            base.queue._log(f"V54 agenda atualizada por {len(fresh_keys)} respostas validadas da CAIXA")
        from concurrent.futures import ThreadPoolExecutor
        missing = [slug for slug in _DISPLAY_BY_SLUG if not any(
            k[0] == slug and k[2] == today and v["rank"] <= 1 for k,v in history_values.items())]
        with ThreadPoolExecutor(max_workers=5) as pool:
            for item in pool.map(_fetch_lotogestao, missing):
                if item and item["data"] in dates:
                    slug = base.caixa_fallback._slug("", item["loteria"])
                    entry = (slug, item["concurso"], item["data"])
                    if entry not in history_values or item["rank"] < history_values[entry]["rank"]:
                        history_values[entry] = item
    # O histórico pode ter dados de contingência. O resultado da CAIXA ganha prioridade.
    published = 0
    errors = []
    for date in dates:
        if date != today and getattr(_publish_regular_results, "upload_limited", False):
            break
        try:
            published += _process_date_decoupled(
                date, today=today, config=config, worksheet=worksheet,
                values=worksheet.get_all_values(), api_spreadsheet=api_spreadsheet,
                calendar_values=calendar_values, history_values=history_values,
                cofre_get=cofre_get, cofre_cache=cofre_cache,
                current_cycle=morning_catchup and date == yesterday,
            )
        except Exception as exc:
            errors.append(date)
            base.queue._log(f"V47 falha em {date}: {type(exc).__name__}: {exc}")
    if getattr(_publish_regular_results, "upload_limited", False):
        errors.append("YouTube recusou novos envios (uploadLimitExceeded/quotaExceeded); pendências preservadas")
    if errors:
        raise RuntimeError("V51 publicação incompleta: " + ", ".join(errors))
    if getattr(_publish_regular_results, "failures", []):
        raise RuntimeError("V54 falha de publicação: " + "; ".join(_publish_regular_results.failures))
    return published
