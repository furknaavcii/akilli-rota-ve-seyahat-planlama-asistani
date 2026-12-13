"""Oluşturulan seyahat planını detaylı Markdown ve fotoğraflı HTML raporuna dönüştüren modül."""

from __future__ import annotations

import html
from pathlib import Path
from urllib.parse import quote_plus

from src.data_loader import normalize_text
from src.models import TripPlan

MODE_LABELS: dict[str, str] = {
    "ucak": "Uçak",
    "otobus": "Otobüs",
    "tren": "Tren / YHT",
    "arac": "Kişisel Araç",
}

TIME_SLOTS: tuple[str, ...] = (
    "09:30 (Sabah)",
    "13:00 (Öğle)",
    "15:30 (Öğleden Sonra)",
    "18:30 (Akşam)",
    "20:30 (Gece)",
)


class TripExporter:
    """TripPlan nesnesini kapsamlı Markdown veya fotoğraflı görsel HTML raporuna dönüştürür."""

    @staticmethod
    def _format_try(amount: float) -> str:
        return f"{amount:,.0f} TL".replace(",", ".")

    @classmethod
    def _format_dual_currency(cls, amount_try: float, plan: TripPlan) -> str:
        """Yurt dışı gezilerde TL tutarının yanında hedef para birimi karşılığını gösterir."""
        base = cls._format_try(amount_try)
        target_code = plan.city.currency.upper()
        if target_code == "TRY":
            return base
        rate = plan.exchange_rates_try.get(target_code)
        if rate and rate > 0:
            converted = amount_try / rate
            formatted = f"{converted:,.0f}".replace(",", ".")
            return f"{base} (~{formatted} {target_code})"
        return base

    @staticmethod
    def _maps_url(name: str, lat: float, lon: float) -> str:
        if lat != 0.0 or lon != 0.0:
            return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(name)}"

    def to_markdown(self, plan: TripPlan) -> str:
        """Seyahat planını kapsamlı Markdown gezi rehberi olarak üretir."""
        b = plan.budget
        t = plan.transport
        h = plan.hotel
        mode_label = MODE_LABELS.get(t.mode.value, t.mode.value)
        trip_type = "Gidiş-Dönüş" if t.round_trip else "Tek Yön"
        visa_text = "Gerekli" if plan.city.visa_required else "Gerekmiyor"

        lines: list[str] = [
            f"# {plan.city.name}, {plan.city.country} — Seyahat Planı",
            "",
            f"> {plan.city.description}",
            "",
            "## Gezi Özeti",
            f"- **Çıkış Şehri:** {t.departure_city}",
            f"- **Hedef:** {plan.city.name}, {plan.city.country}",
            f"- **Süre:** {plan.request.days} Gün ({max(0, plan.request.days - 1)} Gece)",
            f"- **Kişi Sayısı:** {plan.request.travelers}",
            f"- **Bütçe Seviyesi:** {plan.request.budget_tier.value.capitalize()}",
            f"- **En İyi Dönemler:** {', '.join(plan.city.best_seasons) if plan.city.best_seasons else '-'}",
            f"- **Vize Durumu:** {visa_text}",
        ]

        if plan.weather is not None:
            w = plan.weather
            lines.extend(
                [
                    "",
                    "## Güncel Hava Durumu (Canlı)",
                    f"- **Anlık Durum:** {w.temperature_c:.1f}°C, {w.condition_tr} (Rüzgar: {w.wind_kmh:.1f} km/sa)",
                    f"- **3 Günlük Sıcaklık Aralığı:** {w.min_temp_c:.1f}°C – {w.max_temp_c:.1f}°C",
                ]
            )
            if w.clothing_advice:
                lines.append(f"- **Valiz & Kıyafet Önerisi:** {w.clothing_advice}")

        lines.extend(
            [
                "",
                "## Seçilen Ulaşım Bilgisi",
                f"- **Tür:** {mode_label} ({trip_type})",
                f"- **Firma / Sağlayıcı:** {t.provider} ({t.source})",
                f"- **Tek Yön Süre / Mesafe:** {t.one_way_duration_hours:.1f} saat / {t.distance_km} km",
                f"- **Kişi Başı / Toplam:** {self._format_try(t.per_person_cost_try)} / "
                f"**{self._format_try(t.total_cost_try)}**",
            ]
        )
        if t.details:
            lines.append(f"- **Detay:** {t.details}")

        if plan.all_transport_options:
            lines.extend(
                [
                    "",
                    "### Tüm Ulaşım Alternatifleri Karşılaştırması",
                    "| Tür | Firma | Süre | Tek Yön / Kişi | Toplam Tutar | Not |",
                    "| :--- | :--- | :---: | ---: | ---: | :--- |",
                ]
            )
            for opt in plan.all_transport_options:
                marker = " ✓" if opt.provider == t.provider and opt.mode == t.mode else ""
                lines.append(
                    f"| {MODE_LABELS.get(opt.mode.value, opt.mode.value)} | "
                    f"{opt.provider}{marker} | {opt.one_way_duration_hours:.1f} sa | "
                    f"{self._format_try(opt.one_way_per_person_try)} | "
                    f"{self._format_try(opt.total_cost_try)} | {opt.details or '-'} |"
                )

        lines.extend(
            [
                "",
                "## Konaklama Seçimi",
                f"- **Otel:** {h.name} ({h.tier.value.capitalize()} — {h.rating}/5.0) [{h.source}]",
                f"- **Bölge:** {h.district}",
                f"- **Gecelik Oda Fiyatı:** {self._format_try(h.nightly_price_try)}",
                f"- **Kahvaltı:** {'Dahil' if h.breakfast_included else 'Hariç'}",
                f"- **Olanaklar:** {', '.join(h.amenities) if h.amenities else '-'}",
            ]
        )

        if plan.alternative_hotels:
            lines.extend(
                [
                    "",
                    "### Alternatif Otel Seçenekleri",
                    "| Otel | Seviye | Bölge | Puan | Gecelik |",
                    "| :--- | :---: | :--- | :---: | ---: |",
                ]
            )
            for alt in plan.alternative_hotels[:8]:
                marker = " ✓" if alt.name == h.name else ""
                lines.append(
                    f"| {alt.name}{marker} | {alt.tier.value} | {alt.district} | "
                    f"{alt.rating:.1f}/5 | {self._format_try(alt.nightly_price_try)} |"
                )

        lines.extend(["", "## Detaylı Günlük Gezi Rotası"])
        if plan.daily_plans:
            for day in plan.daily_plans:
                lines.append(f"### {day.day_number}. Gün — {day.theme}")
                lines.append(
                    f"_Tahmini Gezi Süresi: {day.estimated_hours:.1f} saat | "
                    f"Giriş Ücretleri: {self._format_try(day.estimated_activity_cost_try)}_"
                )
                for idx, place in enumerate(day.attractions):
                    slot = TIME_SLOTS[idx % len(TIME_SLOTS)]
                    fee = (
                        "Ücretsiz"
                        if place.entry_fee_try == 0
                        else self._format_try(place.entry_fee_try)
                    )
                    maps_link = self._maps_url(place.name, place.lat, place.lon)
                    lines.append(
                        f"- **{slot} — {place.name}** ({place.category}, {place.duration_hours:.1f} sa, {fee}) "
                        f"— {place.description} ([Harita]({maps_link}))"
                    )
                if day.meals_suggestion:
                    lines.append(f"- **Yemek & Mola Önerisi:** {day.meals_suggestion}")
                if day.schedule_notes:
                    lines.append(f"- **Günün İpucu:** {day.schedule_notes}")
                lines.append("")
        else:
            lines.append("_Günlük rota henüz oluşturulmadı._")
            lines.append("")

        if plan.city.local_dishes:
            lines.append("## Ne Yenir? (Yöresel Lezzet Rehberi)")
            for dish in plan.city.local_dishes:
                lines.append(f"- {dish}")
            lines.append("")

        if plan.city.travel_tips:
            lines.append("## Pratik Seyahat İpuçları")
            for tip in plan.city.travel_tips:
                lines.append(f"- {tip}")
            lines.append("")

        lines.extend(
            [
                "## Bütçe Dökümü",
                "| Kalem | Tutar |",
                "| :--- | ---: |",
                f"| Ulaşım | {self._format_try(b.transport_try)} |",
                f"| Konaklama | {self._format_try(b.accommodation_try)} |",
                f"| Yeme & İçme | {self._format_try(b.food_try)} |",
                f"| Müze & Aktiviteler | {self._format_try(b.activities_try)} |",
                f"| Şehir İçi Ulaşım | {self._format_try(b.local_transport_try)} |",
                f"| Beklenmedik Gider Payı (%10) | {self._format_try(b.contingency_try)} |",
                f"| **GENEL TOPLAM** | **{self._format_dual_currency(b.total_try, plan)}** |",
                "",
                f"- **Kişi Başı Toplam:** {self._format_dual_currency(b.per_person_try, plan)}",
                f"- **Günlük Ortalama:** {self._format_dual_currency(b.daily_average_try, plan)}",
            ]
        )

        if b.max_budget_try is not None:
            status = (
                f"Bütçenize uygun ({self._format_try(b.budget_difference_try)} kalan)"
                if b.is_within_budget
                else f"Bütçeyi {self._format_try(abs(b.budget_difference_try))} aşıyor"
            )
            lines.append(
                f"- **Hedef Bütçe ({self._format_try(b.max_budget_try)}):** {status}"
            )

        if b.savings_tips:
            lines.append("")
            lines.append("## Bütçe Önerileri ve Notlar")
            for tip in b.savings_tips:
                lines.append(f"- {tip}")

        return "\n".join(lines) + "\n"

    def to_html(self, plan: TripPlan) -> str:
        """Seyahat planını fotoğraflı, karşılaştırma tablolu kapsamlı HTML raporuna dönüştürür."""
        b = plan.budget
        t = plan.transport
        h = plan.hotel
        esc = html.escape
        mode_label = MODE_LABELS.get(t.mode.value, t.mode.value)

        hero_bg = (
            f"background-image: linear-gradient(135deg, rgba(15, 23, 42, 0.78), rgba(15, 118, 110, 0.72)), "
            f"url('{esc(plan.city.image_url)}'); background-size: cover; background-position: center;"
            if plan.city.image_url
            else "background: linear-gradient(135deg, #1d4ed8, #0f766e);"
        )

        budget_items = [
            ("Ulaşım", b.transport_try, "#2563eb"),
            ("Konaklama", b.accommodation_try, "#0d9488"),
            ("Yeme & İçme", b.food_try, "#f59e0b"),
            ("Müze & Aktiviteler", b.activities_try, "#8b5cf6"),
            ("Şehir İçi Ulaşım", b.local_transport_try, "#64748b"),
            ("Beklenmedik Gider (%10)", b.contingency_try, "#ec4899"),
        ]
        total_safe = b.total_try if b.total_try > 0 else 1.0
        bars_html = "\n".join(
            f"""
            <div class="bar-row">
              <div class="bar-label"><span>{esc(label)}</span><strong>{self._format_try(val)} ({(val / total_safe) * 100:.0f}%)</strong></div>
              <div class="bar-track"><div class="bar-fill" style="width:{(val / total_safe) * 100:.1f}%;background:{color};"></div></div>
            </div>
            """
            for label, val, color in budget_items
        )

        weather_card_html = ""
        if plan.weather is not None:
            w = plan.weather
            advice_html = (
                f"<div class='advice'>{esc(w.clothing_advice)}</div>"
                if w.clothing_advice
                else ""
            )
            weather_card_html = (
                "<div class='card'>"
                "<h2>Güncel Hava Durumu</h2>"
                f"<div class='big-num' style='color:#0f766e'>{w.temperature_c:.1f}°C</div>"
                f"<p><strong>{esc(w.condition_tr)}</strong></p>"
                f"<div class='muted'>3 günlük: {w.min_temp_c:.1f}°C – {w.max_temp_c:.1f}°C • "
                f"Rüzgar: {w.wind_kmh:.1f} km/sa</div>"
                f"{advice_html}"
                "</div>"
            )

        transport_table_html = ""
        if plan.all_transport_options:
            rows = "".join(
                f"<tr class='{'selected-row' if (o.provider == t.provider and o.mode == t.mode) else ''}'>"
                f"<td>{esc(MODE_LABELS.get(o.mode.value, o.mode.value))}</td>"
                f"<td><strong>{esc(o.provider)}</strong>{' <span class=\"pill\">Seçildi</span>' if (o.provider == t.provider and o.mode == t.mode) else ''}</td>"
                f"<td>{o.one_way_duration_hours:.1f} sa</td>"
                f"<td style='text-align:right'>{self._format_try(o.one_way_per_person_try)}</td>"
                f"<td style='text-align:right'><strong>{self._format_try(o.total_cost_try)}</strong></td>"
                f"<td>{esc(o.details or '-')}</td>"
                f"</tr>"
                for o in plan.all_transport_options
            )
            transport_table_html = f"""
            <section class="card">
              <h2>Ulaşım & Firma Karşılaştırması ({esc(t.departure_city)} → {esc(plan.city.name)})</h2>
              <table>
                <thead><tr><th>Tür</th><th>Firma</th><th>Süre</th><th style="text-align:right">Tek Yön / Kişi</th><th style="text-align:right">Toplam</th><th>Detay</th></tr></thead>
                <tbody>{rows}</tbody>
              </table>
            </section>
            """

        hotels_table_html = ""
        if plan.alternative_hotels:
            h_rows = "".join(
                f"<tr class='{'selected-row' if alt.name == h.name else ''}'>"
                f"<td><strong>{esc(alt.name)}</strong>{' <span class=\"pill\">Seçildi</span>' if alt.name == h.name else ''}</td>"
                f"<td><span class='tag'>{esc(alt.tier.value)}</span></td>"
                f"<td>{esc(alt.district)}</td>"
                f"<td>{alt.rating:.1f} / 5</td>"
                f"<td>{'Dahil' if alt.breakfast_included else 'Hariç'}</td>"
                f"<td style='text-align:right'><strong>{self._format_try(alt.nightly_price_try)}</strong></td>"
                f"</tr>"
                for alt in plan.alternative_hotels[:10]
            )
            hotels_table_html = f"""
            <section class="card">
              <h2>Konaklama Alternatifleri ({esc(h.source)})</h2>
              <table>
                <thead><tr><th>Otel Adı</th><th>Seviye</th><th>Bölge</th><th>Puan</th><th>Kahvaltı</th><th style="text-align:right">Gecelik</th></tr></thead>
                <tbody>{h_rows}</tbody>
              </table>
            </section>
            """

        days_html_parts: list[str] = []
        for day in plan.daily_plans:
            place_cards: list[str] = []
            for idx, p in enumerate(day.attractions):
                slot = TIME_SLOTS[idx % len(TIME_SLOTS)]
                fee = "Ücretsiz" if p.entry_fee_try == 0 else self._format_try(p.entry_fee_try)
                maps_link = self._maps_url(p.name, p.lat, p.lon)
                img_block = (
                    f"<img class='place-img' src='{esc(p.image_url)}' alt='{esc(p.name)}' "
                    f"loading='lazy' referrerpolicy='no-referrer' "
                    f"onerror=\"this.style.display='none'\" />"
                    if p.image_url
                    else "<div class='place-img placeholder'>🗺️</div>"
                )
                place_cards.append(
                    f"""
                    <div class="place-card">
                      {img_block}
                      <div class="place-body">
                        <div class="slot">{esc(slot)}</div>
                        <h4>{esc(p.name)} <span class="tag">{esc(p.category)}</span></h4>
                        <div class="muted">★ {p.rating:.1f} • {esc(p.district)} • {p.duration_hours:.1f} saat • {fee}</div>
                        <p class="desc">{esc(p.description)}</p>
                        <a class="map-link" href="{esc(maps_link)}" target="_blank" rel="noopener">Google Maps'te Konumu Gör →</a>
                      </div>
                    </div>
                    """
                )
            meal_html = (
                f"<div class='day-note'>🍽️ <strong>Yeme & İçme Önerisi:</strong> {esc(day.meals_suggestion)}</div>"
                if day.meals_suggestion
                else ""
            )
            note_html = (
                f"<div class='day-note'>💡 <strong>Günün İpucu:</strong> {esc(day.schedule_notes)}</div>"
                if day.schedule_notes
                else ""
            )
            days_html_parts.append(
                f"""
                <div class="day-card">
                  <div class="day-header">
                    <h3>{day.day_number}. Gün — {esc(day.theme)}</h3>
                    <span class="muted">⏱️ {day.estimated_hours:.1f} saat • 🎟️ {self._format_try(day.estimated_activity_cost_try)}</span>
                  </div>
                  <div class="places-list">{''.join(place_cards)}</div>
                  {meal_html}
                  {note_html}
                </div>
                """
            )
        days_section = (
            "\n".join(days_html_parts)
            if days_html_parts
            else "<p class='muted'>Günlük rota henüz oluşturulmadı.</p>"
        )

        dishes_html = ""
        if plan.city.local_dishes:
            chips = "".join(f"<span class='dish-chip'>🍴 {esc(d)}</span>" for d in plan.city.local_dishes)
            dishes_html = f"<section class='card'><h2>Ne Yenir? (Yöresel Lezzet Rehberi)</h2><div class='chips'>{chips}</div></section>"

        tips_all = list(b.savings_tips) + list(plan.city.travel_tips)
        tips_html = ""
        if tips_all:
            items = "".join(f"<li>{esc(tip)}</li>" for tip in tips_all)
            tips_html = f"<section class='card'><h2>Bütçe Önerileri & Seyahat İpuçları</h2><ul>{items}</ul></section>"

        hotel_img_html = (
            f"<img class='hotel-thumb' src='{esc(h.image_url)}' alt='{esc(h.name)}' />"
            if h.image_url
            else ""
        )
        dual_total_str = self._format_dual_currency(b.total_try, plan)
        flights_url = f"https://www.google.com/travel/flights?q={quote_plus(f'Flights from {t.departure_city} to {plan.city.name}')}&curr=TRY&hl=tr"
        hotels_url = f"https://www.google.com/travel/hotels?q={quote_plus(f'{plan.city.name} otelleri')}&curr=TRY&hl=tr"
        dep_slug = normalize_text(t.departure_city.split("(")[0]).replace(" ", "-")
        dest_slug = normalize_text(plan.city.name.split("(")[0]).replace(" ", "-")
        obilet_url = f"https://www.obilet.com/otobus-bileti/{dep_slug}-{dest_slug}"
        obilet_btn = (
            f"<a class='btn secondary' style='background:#b91c1c' href='{esc(obilet_url)}' target='_blank' rel='noopener'>Obilet'te {esc(t.departure_city)} → {esc(plan.city.name.split(' (')[0])} Otobüsleri</a>"
            if plan.city.is_domestic
            else ""
        )

        return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(plan.city.name)} — Detaylı Seyahat Rehberi</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; background: #f1f5f9; color: #0f172a; margin: 0; padding: 24px; line-height: 1.5; }}
    .container {{ max-width: 1020px; margin: 0 auto; }}
    .hero {{ {hero_bg} color: #fff; padding: 36px 32px; border-radius: 18px; margin-bottom: 22px; box-shadow: 0 10px 30px rgba(15, 23, 42, 0.18); }}
    .hero h1 {{ margin: 0 0 8px 0; font-size: 2rem; }}
    .hero p {{ margin: 6px 0; opacity: 0.95; }}
    .hero-badges {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }}
    .hero-badge {{ background: rgba(255,255,255,0.2); backdrop-filter: blur(4px); padding: 5px 12px; border-radius: 999px; font-size: 0.88rem; font-weight: 600; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 20px; }}
    .card, .day-card {{ background: #fff; border-radius: 14px; padding: 22px; box-shadow: 0 2px 12px rgba(15, 23, 42, 0.06); margin-bottom: 18px; }}
    h2 {{ margin: 0 0 14px 0; font-size: 1.22rem; color: #0f172a; }}
    .big-num {{ font-size: 1.65rem; font-weight: 700; color: #1d4ed8; margin: 6px 0; }}
    .muted {{ color: #64748b; font-size: 0.9rem; }}
    .advice {{ margin-top: 8px; padding: 8px 10px; background: #f0fdfa; border-left: 3px solid #0d9488; font-size: 0.86rem; color: #115e59; border-radius: 4px; }}
    .tag {{ background: #e0f2fe; color: #0369a1; font-size: 0.76rem; padding: 2px 8px; border-radius: 999px; font-weight: 600; }}
    .pill {{ background: #dcfce7; color: #166534; font-size: 0.72rem; padding: 2px 7px; border-radius: 999px; margin-left: 4px; }}
    .bar-row {{ margin-bottom: 12px; }}
    .bar-label {{ display: flex; justify-content: space-between; font-size: 0.92rem; margin-bottom: 4px; }}
    .bar-track {{ background: #e2e8f0; border-radius: 999px; height: 10px; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
    th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid #e2e8f0; }}
    th {{ color: #475569; font-weight: 600; background: #f8fafc; }}
    .selected-row {{ background: #eff6ff; }}
    .day-header {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; border-bottom: 2px solid #e2e8f0; padding-bottom: 10px; margin-bottom: 14px; }}
    .day-header h3 {{ margin: 0; color: #1e3a8a; }}
    .places-list {{ display: flex; flex-direction: column; gap: 14px; }}
    .place-card {{ display: flex; gap: 16px; border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; background: #f8fafc; }}
    .place-img {{ width: 170px; min-height: 125px; object-fit: cover; flex-shrink: 0; background: #e2e8f0; }}
    .place-img.placeholder {{ display: flex; align-items: center; justify-content: center; font-size: 2rem; color: #64748b; }}
    .place-body {{ padding: 12px 14px 12px 0; flex: 1; }}
    .place-body h4 {{ margin: 3px 0 4px 0; font-size: 1.05rem; }}
    .slot {{ font-size: 0.78rem; font-weight: 700; color: #0f766e; text-transform: uppercase; letter-spacing: 0.03em; }}
    .desc {{ color: #334155; font-size: 0.92rem; margin: 6px 0 8px 0; }}
    .map-link {{ font-size: 0.85rem; color: #2563eb; text-decoration: none; font-weight: 600; }}
    .map-link:hover {{ text-decoration: underline; }}
    .day-note {{ margin-top: 12px; padding: 10px 12px; background: #fffbeb; border-left: 3px solid #f59e0b; border-radius: 6px; font-size: 0.9rem; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .dish-chip {{ background: #fef3c7; color: #92400e; padding: 6px 12px; border-radius: 999px; font-size: 0.9rem; font-weight: 600; }}
    .hotel-thumb {{ width: 100%; height: 110px; object-fit: cover; border-radius: 8px; margin-bottom: 8px; }}
    .actions {{ display: flex; gap: 12px; flex-wrap: wrap; margin-top: 12px; }}
    .btn {{ display: inline-block; padding: 10px 16px; border-radius: 10px; background: #1d4ed8; color: #fff; text-decoration: none; font-weight: 600; font-size: 0.9rem; }}
    .btn.secondary {{ background: #0f766e; }}
    @media (max-width: 640px) {{ .place-card {{ flex-direction: column; }} .place-img {{ width: 100%; height: 160px; }} .place-body {{ padding: 12px; }} }}
  </style>
</head>
<body>
  <div class="container">
    <header class="hero">
      <h1>{esc(plan.city.name)}, {esc(plan.city.country)} — Seyahat Planı</h1>
      <p>{esc(plan.city.description)}</p>
      <div class="hero-badges">
        <span class="hero-badge">🛫 {esc(t.departure_city)} Çıkışlı</span>
        <span class="hero-badge">📅 {plan.request.days} Gün / {max(0, plan.request.days - 1)} Gece</span>
        <span class="hero-badge">👥 {plan.request.travelers} Kişi</span>
        <span class="hero-badge">💼 {esc(plan.request.budget_tier.value.capitalize())} Seviye</span>
        <span class="hero-badge">🛂 {'Vize Gerekli' if plan.city.visa_required else 'Vizesiz / Yurt İçi'}</span>
      </div>
    </header>

    <div class="grid">
      <div class="card">
        <h2>Toplam Bütçe</h2>
        <div class="big-num">{esc(dual_total_str)}</div>
        <div class="muted">Kişi başı: {esc(self._format_dual_currency(b.per_person_try, plan))}</div>
        <div class="muted">Günlük ort.: {esc(self._format_dual_currency(b.daily_average_try, plan))}</div>
      </div>
      <div class="card">
        <h2>Seçilen Ulaşım</h2>
        <p><strong>{esc(mode_label)}</strong> — {esc(t.provider)}</p>
        <div class="muted">{t.one_way_duration_hours:.1f} saat • {t.distance_km} km • {self._format_try(t.total_cost_try)}</div>
        <div class="muted">{esc(t.details)}</div>
      </div>
      <div class="card">
        <h2>Seçilen Otel</h2>
        {hotel_img_html}
        <p><strong>{esc(h.name)}</strong> ({h.rating:.1f}/5.0)</p>
        <div class="muted">{esc(h.district)} • Gecelik {self._format_try(h.nightly_price_try)}</div>
        <div class="muted">{'Kahvaltı Dahil' if h.breakfast_included else 'Kahvaltı Hariç'} • {esc(h.source)}</div>
      </div>
      {weather_card_html}
    </div>

    <section class="card">
      <h2>Bütçe Dağılımı</h2>
      {bars_html}
      <div class="actions">
        <a class="btn" href="{esc(flights_url)}" target="_blank" rel="noopener">Google Flights'ta Güncel Biletleri Gör</a>
        <a class="btn secondary" href="{esc(hotels_url)}" target="_blank" rel="noopener">Google Hotels'te Güncel Otelleri Gör</a>
        {obilet_btn}
      </div>
    </section>

    {transport_table_html}
    {hotels_table_html}

    <section>
      <h2>Detaylı Günlük Gezi Rotası ({plan.request.days} Gün)</h2>
      {days_section}
    </section>

    {dishes_html}
    {tips_html}
  </div>
</body>
</html>
"""

    def save_markdown(self, plan: TripPlan, output_path: Path | str) -> Path:
        """Markdown raporunu dosyaya kaydeder."""
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_markdown(plan), encoding="utf-8")
        return path

    def save_html(self, plan: TripPlan, output_path: Path | str) -> Path:
        """HTML raporunu dosyaya kaydeder."""
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_html(plan), encoding="utf-8")
        return path
