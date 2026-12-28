"""Retomada autorizada de uma data, pelos resultados validados já importados."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def validate_date(value, today):
    from datetime import datetime
    day = datetime.strptime(value, "%d/%m/%Y").date()
    current = datetime.strptime(today, "%d/%m/%Y").date()
    if not 1 <= (current - day).days <= 7:
        raise ValueError("A retomada deve estar nos sete dias anteriores ao dia atual.")
    return day.strftime("%d/%m/%Y")


def validated_scope(values, calendar, history, date, publisher):
    """Mantém números de linha e publica apenas concursos completos e validados."""
    base = publisher.base
    allowed = {(base.queue._lottery_key(data["loteria"]), str(data["concurso"]))
               for data in history.values()}
    missing = {display for key, display, contest in base._last_result_targets(calendar, date)
               if (key, str(contest)) not in allowed}
    scoped = [values[0]]
    for row in values[1:]:
        try:
            item = base.queue._row_data(row, values[0])
            pair = (base.queue._lottery_key(item.get("loteria")), base.cal._contest_key(item.get("concurso")))
            if str(item.get("data") or "").strip() == date and pair not in allowed:
                missing.add(str(item.get("loteria") or ""))
                scoped.append([])
                continue
        except Exception:
            pass
        scoped.append(row)
    index = base.cal._header_index(calendar[0], "loteria") if calendar else None
    keys = {pair[0] for pair in allowed}
    selected_calendar = ([calendar[0]] + [row for row in calendar[1:]
        if base.queue._lottery_key(base.cal._cell(row, index)) in keys]) if calendar else []
    return scoped, selected_calendar, sorted(missing)


def recover(date):
    # Mesmas correções visuais, descrições e vozes do publicador em produção.
    import daily_video_v19_short_fix
    import daily_video_v19_dupla_fix
    import daily_video_v19_branding_fix
    import daily_video_v19_short_duration_fix_v28
    import daily_video_v19_cta_fix
    import daily_queue_v19_policy_fix
    import daily_growth_v20
    import daily_video_v19_power_thumbnail_v29
    import approved_thumbnail_templates_v31
    import youtube_description_link_fix_v32
    import pending_alert_fix_v28 as publisher

    base = publisher.base
    config = base.queue.carregar_config()
    today = base.cal._today(config.timezone)
    date = validate_date(date, today)
    publisher._publish_regular_results.failures = []
    publisher._publish_regular_results.upload_limited = False
    client = base.queue._google_client()
    cache, get = base.queue._load_cofre(client, config)
    worksheet = client.open_by_key(config.google_sheet_id).worksheet(config.sheet_tab)
    values = worksheet.get_all_values()
    if not values:
        raise RuntimeError("A planilha de publicações está vazia.")
    api = client.open_by_key(os.getenv("YOUTUBE_API_CALENDAR_SHEET_ID", base.cal.API_CALENDAR_SHEET_ID_DEFAULT))
    calendar = api.worksheet(os.getenv("YOUTUBE_API_CALENDAR_TAB", base.cal.API_CALENDAR_TAB_DEFAULT)).get_all_values()
    history = publisher._history_snapshot(api, [date])
    if not history:
        raise RuntimeError(f"Não há resultados validados no histórico para {date}.")
    values, calendar, missing = validated_scope(values, calendar, history, date, publisher)
    base.queue._log(f"V55 retomada {date}: {len(history)} resultados validados importados; consolidado normal e Short.")
    published = publisher._process_date_decoupled(
        date, today=today, config=config, worksheet=worksheet, values=values,
        api_spreadsheet=api, calendar_values=calendar, history_values=history,
        cofre_get=get, cofre_cache=cache, current_cycle=True,
    )
    if publisher._publish_regular_results.upload_limited:
        raise RuntimeError("YouTube recusou os envios por limite de upload; fila preservada.")
    if publisher._publish_regular_results.failures:
        raise RuntimeError("Falha de envio: " + "; ".join(publisher._publish_regular_results.failures))
    if not published and not config.dry_run:
        raise RuntimeError("Nenhuma publicação nova confirmada. Conferir pendências ou marcadores já publicados.")
    if missing and not config.dry_run:
        base._upsert_alert_status(api, date, "", "PENDENTE_RESULTADOS | V55 publicados somente concursos completos; faltam: " + ", ".join(missing), config.timezone)
    summary = {"data": date, "consolidados_confirmados": published, "previsao": config.dry_run,
               "concursos_incluidos": sorted(f"{d['loteria']} {d['concurso']}" for d in history.values()),
               "resultados_pendentes": missing}
    Path("output").mkdir(exist_ok=True)
    Path("output/retomada_loterias_v55.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    base.queue._write_step_summary(f"Retomada {date}: {published} consolidado(s) confirmado(s), com vídeo normal e Short.")
    return published


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", required=True)
    recover(parser.parse_args().date)
