"""Oluşturulan seyahat planını Markdown ve HTML formatlarında dışa aktaran modül."""

from __future__ import annotations

import html
from pathlib import Path

from src.models import TripPlan

MODE_LABELS: dict[str, str] = {
    "ucak": "Uçak",
    "otobus": "Otobüs",
    "tren": "Tren / YHT",
    "arac": "Kişisel Araç",
}


class TripExporter:
    """TripPlan nesnesini okunabilir Markdown veya görsel HTML raporuna dönüştürür."""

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

    def to_markdown(self, plan: TripPlan) -> str:
        """Seyahat planını Markdown metni olarak üretir."""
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
            f"- **Süre:** {plan.request.days} Gün",
            f"- **Kişi Sayısı:** {plan.request.travelers}",
            f"- **Bütçe Seviyesi:** {plan.request.budget_tier.value.capitalize()}",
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

        lines.extend(
            [
                "",
                "## Ulaşım Bilgisi",
                f"- **Tür:** {mode_label} ({trip_type})",
                f"- **Sağlayıcı:** {t.provider}",
                f"- **Tek Yön Süre / Mesafe:** {t.one_way_duration_hours:.1f} saat / {t.distance_km} km",
                f"- **Kişi Başı / Toplam:** {self._format_try(t.per_person_cost_try)} / "
                f"**{self._format_try(t.total_cost_try)}**",
                "",
                "## Konaklama Önerisi",
                f"- **Otel:** {h.name} ({h.tier.value.capitalize()} — {h.rating}/5.0)",
                f"- **Bölge:** {h.district}",
                f"- **Gecelik Oda Fiyatı:** {self._format_try(h.nightly_price_try)}",
                f"- **Kahvaltı:** {'Dahil' if h.breakfast_included else 'Hariç'}",
                f"- **Olanaklar:** {', '.join(h.amenities) if h.amenities else '-'}",
                "",
                "## Günlük Gezi Rotası",
            ]
        )

        if plan.daily_plans:
            for day in plan.daily_plans:
                lines.append(f"### {day.day_number}. Gün — {day.theme}")
                lines.append(
                    f"_Tahmini Süre: {day.estimated_hours:.1f} saat | "
                    f"Giriş Ücretleri: {self._format_try(day.estimated_activity_cost_try)}_"
                )
                for idx, place in enumerate(day.attractions, start=1):
                    fee = (
                        "Ücretsiz"
                        if place.entry_fee_try == 0
                        else self._format_try(place.entry_fee_try)
                    )
                    lines.append(
                        f"{idx}. **{place.name}** ({place.category}, {place.duration_hours:.1f} sa, {fee}) "
                        f"— {place.description}"
                    )
                lines.append("")
        else:
            lines.append("_Günlük rota henüz oluşturulmadı._")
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
            lines.append("## Öneriler ve Notlar")
            for tip in b.savings_tips:
                lines.append(f"- {tip}")

        return "\n".join(lines) + "\n"

    def to_html(self, plan: TripPlan) -> str:
        """Seyahat planını tarayıcıda açılabilen tek dosyalık HTML raporuna dönüştürür."""
        b = plan.budget
        t = plan.transport
        h = plan.hotel
        esc = html.escape
        mode_label = MODE_LABELS.get(t.mode.value, t.mode.value)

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
              <div class="bar-label"><span>{esc(label)}</span><strong>{self._format_try(val)}</strong></div>
              <div class="bar-track"><div class="bar-fill" style="width:{(val / total_safe) * 100:.1f}%;background:{color};"></div></div>
            </div>
            """
            for label, val, color in budget_items
        )

        days_html_parts: list[str] = []
        for day in plan.daily_plans:
            places_li = "".join(
                f"<li><strong>{esc(p.name)}</strong> "
                f"<span class='tag'>{esc(p.category)}</span> "
                f"<span class='muted'>({p.duration_hours:.1f} sa • "
                f"{'Ücretsiz' if p.entry_fee_try == 0 else self._format_try(p.entry_fee_try)})</span>"
                f"<div class='desc'>{esc(p.description)}</div></li>"
                for p in day.attractions
            )
            days_html_parts.append(
                f"""
                <div class="day-card">
                  <h3>{day.day_number}. Gün — {esc(day.theme)}</h3>
                  <p class="muted">Tahmini süre: {day.estimated_hours:.1f} saat • Aktivite ücreti: {self._format_try(day.estimated_activity_cost_try)}</p>
                  <ol>{places_li}</ol>
                </div>
                """
            )
        days_section = (
            "\n".join(days_html_parts)
            if days_html_parts
            else "<p class='muted'>Günlük rota henüz oluşturulmadı.</p>"
        )

        tips_html = ""
        if b.savings_tips:
            items = "".join(f"<li>{esc(tip)}</li>" for tip in b.savings_tips)
            tips_html = f"<section class='card'><h2>Öneriler ve Notlar</h2><ul>{items}</ul></section>"

        weather_card_html = ""
        if plan.weather is not None:
            w = plan.weather
            weather_card_html = (
                "<div class='card'>"
                "<h2>Güncel Hava Durumu</h2>"
                f"<p><strong>{w.temperature_c:.1f}°C</strong> — {esc(w.condition_tr)}</p>"
                f"<div class='muted'>3 günlük aralık: {w.min_temp_c:.1f}°C / {w.max_temp_c:.1f}°C • "
                f"Rüzgar: {w.wind_kmh:.1f} km/sa</div>"
                "</div>"
            )

        dual_total_str = self._format_dual_currency(b.total_try, plan)

        return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(plan.city.name)} Seyahat Planı</title>
  <style>
    body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #f1f5f9; color: #0f172a; margin: 0; padding: 24px; }}
    .container {{ max-width: 900px; margin: 0 auto; }}
    .hero {{ background: linear-gradient(135deg, #1d4ed8, #0f766e); color: #fff; padding: 28px; border-radius: 16px; margin-bottom: 20px; }}
    .hero h1 {{ margin: 0 0 8px 0; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-bottom: 20px; }}
    .card, .day-card {{ background: #fff; border-radius: 14px; padding: 20px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06); margin-bottom: 16px; }}
    h2 {{ margin-top: 0; font-size: 1.2rem; color: #1e293b; }}
    .big-num {{ font-size: 1.8rem; font-weight: 700; color: #1d4ed8; margin: 8px 0; }}
    .muted {{ color: #64748b; font-size: 0.92rem; }}
    .tag {{ background: #e0f2fe; color: #0369a1; font-size: 0.78rem; padding: 2px 8px; border-radius: 999px; margin-left: 6px; }}
    .desc {{ color: #475569; font-size: 0.9rem; margin: 4px 0 10px 0; }}
    .bar-row {{ margin-bottom: 12px; }}
    .bar-label {{ display: flex; justify-content: space-between; font-size: 0.92rem; margin-bottom: 4px; }}
    .bar-track {{ background: #e2e8f0; border-radius: 999px; height: 10px; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
  </style>
</head>
<body>
  <div class="container">
    <header class="hero">
      <h1>{esc(plan.city.name)}, {esc(plan.city.country)} — Seyahat Planı</h1>
      <p>{esc(plan.city.description)}</p>
      <p><strong>{esc(t.departure_city)}</strong> çıkışlı • {plan.request.days} Gün • {plan.request.travelers} Kişi • {esc(plan.request.budget_tier.value.capitalize())} Seviye</p>
    </header>

    <div class="grid">
      <div class="card">
        <h2>Toplam Bütçe</h2>
        <div class="big-num">{esc(dual_total_str)}</div>
        <div class="muted">Kişi başı: {esc(self._format_dual_currency(b.per_person_try, plan))} • Günlük ort.: {esc(self._format_dual_currency(b.daily_average_try, plan))}</div>
      </div>
      {weather_card_html}
      <div class="card">
        <h2>Ulaşım</h2>
        <p><strong>{esc(mode_label)}</strong> — {esc(t.provider)}</p>
        <div class="muted">{t.one_way_duration_hours:.1f} saat • {t.distance_km} km • {self._format_try(t.total_cost_try)}</div>
      </div>
      <div class="card">
        <h2>Konaklama</h2>
        <p><strong>{esc(h.name)}</strong> ({h.rating}/5.0)</p>
        <div class="muted">{esc(h.district)} • Gecelik {self._format_try(h.nightly_price_try)}</div>
      </div>
    </div>

    <section class="card">
      <h2>Bütçe Dağılımı</h2>
      {bars_html}
    </section>

    <section class="card">
      <h2>Günlük Gezi Rotası</h2>
      {days_section}
    </section>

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
