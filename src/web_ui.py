"""[Aşama 2] Python standart kütüphanesi (http.server) ile yerel modern web arayüzü."""

from __future__ import annotations

import json
import os
import threading
import uuid
import webbrowser
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from src.exporter import MODE_LABELS
from src.models import (
    AffordableCityOption,
    BudgetTier,
    Hotel,
    Season,
    TransportEstimate,
    TransportMode,
    TripPlan,
    TripRequest,
    WeatherSummary,
)
from src.planner import TripPlanService
from src.route_planner import RoutePlanner


def _serialize_hotel(hotel: Hotel) -> dict[str, Any]:
    return {
        "name": hotel.name,
        "tier": hotel.tier.value,
        "nightly_price_try": hotel.nightly_price_try,
        "rating": hotel.rating,
        "district": hotel.district,
        "breakfast_included": hotel.breakfast_included,
        "amenities": list(hotel.amenities),
        "source": hotel.source,
        "image_url": hotel.image_url,
    }


def _serialize_transport(opt: TransportEstimate) -> dict[str, Any]:
    return {
        "departure_city": opt.departure_city,
        "destination_name": opt.destination_name,
        "mode": opt.mode.value,
        "mode_label": MODE_LABELS.get(opt.mode.value, opt.mode.value),
        "provider": opt.provider,
        "one_way_duration_hours": opt.one_way_duration_hours,
        "distance_km": opt.distance_km,
        "round_trip": opt.round_trip,
        "travelers": opt.travelers,
        "season_multiplier": opt.season_multiplier,
        "one_way_per_person_try": opt.one_way_per_person_try,
        "per_person_cost_try": opt.per_person_cost_try,
        "total_cost_try": opt.total_cost_try,
        "source": opt.source,
        "details": opt.details,
    }


def _serialize_weather(weather: Optional[WeatherSummary]) -> Optional[dict[str, Any]]:
    if weather is None:
        return None
    return {
        "city_name": weather.city_name,
        "temperature_c": weather.temperature_c,
        "condition_tr": weather.condition_tr,
        "wind_kmh": weather.wind_kmh,
        "min_temp_c": weather.min_temp_c,
        "max_temp_c": weather.max_temp_c,
        "clothing_advice": weather.clothing_advice,
    }


def _serialize_plan(plan: TripPlan, plan_id: str, service: TripPlanService) -> dict[str, Any]:
    return {
        "plan_id": plan_id,
        "request": {
            "departure_city": plan.request.departure_city,
            "destination_id": plan.request.destination_id,
            "days": plan.request.days,
            "travelers": plan.request.travelers,
            "budget_tier": plan.request.budget_tier.value,
            "season": plan.request.season.value,
            "interests": list(plan.request.interests),
            "max_budget_try": plan.request.max_budget_try,
            "round_trip": plan.request.round_trip,
        },
        "city": {
            "id": plan.city.id,
            "name": plan.city.name,
            "country": plan.city.country,
            "is_domestic": plan.city.is_domestic,
            "currency": plan.city.currency,
            "visa_required": plan.city.visa_required,
            "description": plan.city.description,
            "best_seasons": list(plan.city.best_seasons),
            "image_url": plan.city.image_url,
            "local_dishes": list(plan.city.local_dishes),
            "travel_tips": list(plan.city.travel_tips),
        },
        "weather": _serialize_weather(plan.weather),
        "transport": _serialize_transport(plan.transport),
        "all_transport_options": [_serialize_transport(o) for o in plan.all_transport_options],
        "hotel": _serialize_hotel(plan.hotel),
        "alternative_hotels": [_serialize_hotel(h) for h in plan.alternative_hotels],
        "daily_plans": [
            {
                "day_number": d.day_number,
                "theme": d.theme,
                "estimated_hours": d.estimated_hours,
                "estimated_activity_cost_try": d.estimated_activity_cost_try,
                "route_distance_km": RoutePlanner.calculate_route_distance_km(d.attractions),
                "meals_suggestion": d.meals_suggestion,
                "schedule_notes": d.schedule_notes,
                "attractions": [
                    {
                        "name": a.name,
                        "category": a.category,
                        "entry_fee_try": a.entry_fee_try,
                        "duration_hours": a.duration_hours,
                        "rating": a.rating,
                        "district": a.district,
                        "lat": a.lat,
                        "lon": a.lon,
                        "description": a.description,
                        "image_url": a.image_url,
                    }
                    for a in d.attractions
                ],
            }
            for d in plan.daily_plans
        ],
        "budget": {
            "transport_try": plan.budget.transport_try,
            "accommodation_try": plan.budget.accommodation_try,
            "food_try": plan.budget.food_try,
            "activities_try": plan.budget.activities_try,
            "local_transport_try": plan.budget.local_transport_try,
            "contingency_try": plan.budget.contingency_try,
            "total_try": plan.budget.total_try,
            "per_person_try": plan.budget.per_person_try,
            "daily_average_try": plan.budget.daily_average_try,
            "max_budget_try": plan.budget.max_budget_try,
            "is_within_budget": plan.budget.is_within_budget,
            "budget_difference_try": plan.budget.budget_difference_try,
            "savings_tips": list(plan.budget.savings_tips),
        },
        "exchange_rates_try": dict(plan.exchange_rates_try),
        "route_summary": RoutePlanner.summarize_route(plan.daily_plans),
        "links": {
            "google_flights": service.live_client.build_google_flights_url(
                plan.transport.departure_city, plan.city.name, days=plan.request.days
            ),
            "google_hotels": service.live_client.build_google_hotels_url(plan.city.name),
            "obilet": (
                service.live_client.build_obilet_bus_url(
                    plan.transport.departure_city, plan.city.name
                )
                if plan.city.is_domestic
                else ""
            ),
        },
    }


def _serialize_affordable(opt: AffordableCityOption) -> dict[str, Any]:
    return {
        "city_id": opt.city.id,
        "city_name": opt.city.name,
        "country": opt.city.country,
        "is_domestic": opt.city.is_domestic,
        "visa_required": opt.city.visa_required,
        "currency": opt.city.currency,
        "transport_provider": opt.transport.provider,
        "transport_mode": opt.transport.mode.value,
        "transport_cost_try": opt.transport.total_cost_try,
        "hotel_name": opt.hotel.name,
        "hotel_nightly_try": opt.hotel.nightly_price_try,
        "total_try": opt.budget.total_try,
        "per_person_try": opt.budget.per_person_try,
        "remaining_budget_try": opt.remaining_budget_try,
        "local_dishes": list(opt.city.local_dishes[:3]),
    }


def _render_web_page() -> str:
    return """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Akıllı Rota ve Seyahat Planlama Asistanı</title>
  <style>
    :root {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-alt: #f8fafc;
      --text: #0f172a;
      --muted: #64748b;
      --primary: #1d4ed8;
      --primary-dark: #1e40af;
      --teal: #0f766e;
      --border: #e2e8f0;
      --accent: #f59e0b;
      --danger: #dc2626;
      --success: #16a34a;
      --radius: 16px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .topbar {
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 55%, #0f766e 100%);
      color: #fff;
      padding: 26px 24px 20px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.16);
    }
    .topbar-inner { max-width: 1180px; margin: 0 auto; }
    .topbar h1 { margin: 0 0 6px; font-size: 1.75rem; letter-spacing: -0.02em; }
    .topbar p { margin: 0; opacity: 0.9; font-size: 0.96rem; }
    .tabs {
      display: flex;
      gap: 10px;
      margin-top: 18px;
      flex-wrap: wrap;
    }
    .tab-btn {
      border: 1px solid rgba(255,255,255,0.28);
      background: rgba(255,255,255,0.12);
      color: #fff;
      padding: 9px 18px;
      border-radius: 999px;
      cursor: pointer;
      font-weight: 600;
      font-size: 0.92rem;
      transition: all 0.15s ease;
    }
    .tab-btn.active {
      background: #fff;
      color: #0f172a;
      border-color: #fff;
    }
    .container { max-width: 1180px; margin: 22px auto 48px; padding: 0 20px; }
    .tab-panel { display: none; }
    .tab-panel.active { display: block; }
    .card {
      background: var(--surface);
      border-radius: var(--radius);
      padding: 22px;
      box-shadow: 0 3px 14px rgba(15, 23, 42, 0.06);
      margin-bottom: 20px;
      border: 1px solid var(--border);
    }
    .card h2 { margin: 0 0 14px; font-size: 1.18rem; }
    .form-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 14px;
    }
    .field { display: flex; flex-direction: column; gap: 6px; }
    .field label { font-size: 0.84rem; font-weight: 600; color: #334155; }
    .field input, .field select {
      padding: 10px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 10px;
      font-size: 0.94rem;
      background: #fff;
      color: var(--text);
    }
    .chips-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .chip {
      border: 1px solid #cbd5e1;
      background: var(--surface-alt);
      color: #334155;
      padding: 7px 14px;
      border-radius: 999px;
      cursor: pointer;
      font-size: 0.86rem;
      font-weight: 600;
      user-select: none;
    }
    .chip.active {
      background: #dbeafe;
      border-color: var(--primary);
      color: #1e3a8a;
    }
    .actions-row {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
      margin-top: 18px;
    }
    .btn {
      border: none;
      border-radius: 10px;
      padding: 11px 20px;
      font-size: 0.94rem;
      font-weight: 600;
      cursor: pointer;
      background: var(--primary);
      color: #fff;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .btn:hover { background: var(--primary-dark); }
    .btn.secondary { background: var(--teal); }
    .btn.outline {
      background: #fff;
      color: var(--text);
      border: 1px solid #cbd5e1;
    }
    .btn.danger { background: #b91c1c; }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .alert {
      padding: 12px 16px;
      border-radius: 12px;
      margin-bottom: 16px;
      font-size: 0.92rem;
      display: none;
    }
    .alert.show { display: block; }
    .alert.error { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
    .alert.info { background: #eff6ff; color: #1e40af; border: 1px solid #bfdbfe; }
    .hero {
      border-radius: var(--radius);
      padding: 32px;
      color: #fff;
      margin-bottom: 20px;
      background: linear-gradient(135deg, #1d4ed8, #0f766e);
      background-size: cover;
      background-position: center;
      box-shadow: 0 12px 28px rgba(15, 23, 42, 0.16);
    }
    .hero h2 { margin: 0 0 8px; font-size: 1.8rem; color: #fff; }
    .hero p { margin: 0; max-width: 780px; opacity: 0.96; }
    .badges { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
    .badge {
      background: rgba(255,255,255,0.2);
      backdrop-filter: blur(4px);
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.84rem;
      font-weight: 600;
    }
    .summary-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 16px;
      margin-bottom: 20px;
    }
    .big-num { font-size: 1.65rem; font-weight: 700; color: var(--primary); margin: 4px 0; }
    .muted { color: var(--muted); font-size: 0.88rem; }
    .advice {
      margin-top: 10px;
      padding: 9px 11px;
      background: #f0fdfa;
      border-left: 3px solid var(--teal);
      border-radius: 6px;
      font-size: 0.85rem;
      color: #115e59;
    }
    table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
    th { background: var(--surface-alt); color: #475569; font-weight: 600; }
    tr.selectable { cursor: pointer; transition: background 0.12s ease; }
    tr.selectable:hover { background: #f8fafc; }
    tr.selected-row { background: #eff6ff; }
    .pill {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      background: #dcfce7;
      color: #166534;
    }
    .tag {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 600;
      background: #e0f2fe;
      color: #0369a1;
    }
    .split-2 {
      display: grid;
      grid-template-columns: 1.1fr 0.9fr;
      gap: 18px;
    }
    .day-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
      margin-bottom: 16px;
    }
    .day-header {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 8px;
      border-bottom: 2px solid var(--border);
      padding-bottom: 10px;
      margin-bottom: 14px;
    }
    .day-header h3 { margin: 0; color: #1e3a8a; }
    .place-card {
      display: flex;
      gap: 14px;
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      background: var(--surface-alt);
      margin-bottom: 12px;
    }
    .place-img {
      width: 170px;
      min-height: 124px;
      object-fit: cover;
      flex-shrink: 0;
      background: #e2e8f0;
    }
    .place-img.placeholder {
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 2rem;
      color: #64748b;
    }
    .place-body { padding: 12px 14px 12px 0; flex: 1; }
    .place-body h4 { margin: 2px 0 4px; font-size: 1.02rem; }
    .day-note {
      margin-top: 10px;
      padding: 10px 12px;
      background: #fffbeb;
      border-left: 3px solid var(--accent);
      border-radius: 6px;
      font-size: 0.89rem;
    }
    .dish-chip {
      display: inline-block;
      background: #fef3c7;
      color: #92400e;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 0.88rem;
      font-weight: 600;
      margin: 4px 6px 4px 0;
    }
    .budget-chart-wrap {
      display: grid;
      grid-template-columns: 230px 1fr;
      gap: 20px;
      align-items: center;
    }
    .bar-row { margin-bottom: 10px; }
    .bar-label { display: flex; justify-content: space-between; font-size: 0.88rem; margin-bottom: 4px; }
    .bar-track { background: #e2e8f0; border-radius: 999px; height: 10px; overflow: hidden; }
    .bar-fill { height: 100%; border-radius: 999px; }
    .affordable-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 14px;
    }
    .affordable-card {
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px;
      background: var(--surface-alt);
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 10px;
    }
    @media (max-width: 860px) {
      .split-2, .budget-chart-wrap { grid-template-columns: 1fr; }
      .place-card { flex-direction: column; }
      .place-img { width: 100%; height: 160px; }
      .place-body { padding: 12px; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <h1>Akıllı Rota ve Seyahat Planlama Asistanı</h1>
      <p>Türkiye'nin 81 ili ve yurt dışı destinasyonlar için canlı hava durumu, firma karşılaştırması, gerçek oteller, akıllı rota ve bütçe planlayıcı</p>
      <div class="tabs">
        <button class="tab-btn active" data-tab="planner">Seyahat Planlayıcı</button>
        <button class="tab-btn" data-tab="affordable">Bütçeme Göre Şehir Bul</button>
      </div>
    </div>
  </header>

  <main class="container">
    <div id="global-alert" class="alert"></div>

    <section id="tab-planner" class="tab-panel active">
      <div class="card">
        <h2>Seyahat Tercihleri</h2>
        <div class="form-grid">
          <div class="field">
            <label for="dep-city">Çıkış Şehri (81 İl)</label>
            <select id="dep-city"></select>
          </div>
          <div class="field">
            <label for="dest-filter">Hedef Şehir Ara</label>
            <input id="dest-filter" type="text" placeholder="Örn: Kapadokya, Kars, Roma..." />
          </div>
          <div class="field">
            <label for="dest-city">Hedef Şehir</label>
            <select id="dest-city"></select>
          </div>
          <div class="field">
            <label for="days-input">Gün Sayısı (1-30)</label>
            <input id="days-input" type="number" min="1" max="30" value="3" />
          </div>
          <div class="field">
            <label for="travelers-input">Kişi Sayısı (1-20)</label>
            <input id="travelers-input" type="number" min="1" max="20" value="2" />
          </div>
          <div class="field">
            <label for="tier-select">Bütçe Seviyesi</label>
            <select id="tier-select">
              <option value="ekonomik">Ekonomik</option>
              <option value="orta" selected>Orta</option>
              <option value="luks">Lüks</option>
            </select>
          </div>
          <div class="field">
            <label for="season-select">Sezon</label>
            <select id="season-select">
              <option value="dusuk">Düşük Sezon</option>
              <option value="normal" selected>Normal Sezon</option>
              <option value="yuksek">Yüksek Sezon</option>
            </select>
          </div>
          <div class="field">
            <label for="max-budget-input">Hedef Bütçe (TL, opsiyonel)</label>
            <input id="max-budget-input" type="number" min="500" step="500" placeholder="Örn: 35000" />
          </div>
          <div class="field">
            <label for="max-fee-input">Maks. Mekan Giriş Ücreti (TL)</label>
            <input id="max-fee-input" type="number" min="0" step="50" placeholder="Sınırsız" />
          </div>
        </div>

        <div style="margin-top:14px;">
          <strong style="font-size:0.86rem;color:#334155;">İlgi Alanları:</strong>
          <div class="chips-row" id="interest-chips">
            <span class="chip" data-val="tarih">Tarih</span>
            <span class="chip" data-val="kultur">Kültür & Müze</span>
            <span class="chip" data-val="doga">Doğa</span>
            <span class="chip" data-val="gastronomi">Gastronomi</span>
            <span class="chip" data-val="deniz">Deniz & Sahil</span>
            <span class="chip" data-val="alisveris">Çarşı & Alışveriş</span>
          </div>
        </div>

        <div class="actions-row">
          <label style="display:flex;align-items:center;gap:6px;font-size:0.9rem;">
            <input id="round-trip-check" type="checkbox" checked /> Gidiş-Dönüş
          </label>
          <label style="display:flex;align-items:center;gap:6px;font-size:0.9rem;">
            <input id="live-data-check" type="checkbox" checked /> Canlı Hava, Kur, Otel ve Fotoğraf Çek
          </label>
          <button id="plan-submit-btn" class="btn" type="button">Akıllı Gezi Planı Oluştur</button>
        </div>
      </div>

      <div id="plan-result" style="display:none;">
        <div id="hero-box" class="hero"></div>

        <div class="summary-grid" id="summary-cards"></div>

        <div class="card" id="budget-section"></div>

        <div class="split-2">
          <div class="card" id="transport-section"></div>
          <div class="card" id="hotels-section"></div>
        </div>

        <div id="daily-routes-section"></div>
        <div class="card" id="dishes-section"></div>
        <div class="card" id="tips-section"></div>
      </div>
    </section>

    <section id="tab-affordable" class="tab-panel">
      <div class="card">
        <h2>Bütçeme Göre Şehir Bul</h2>
        <div class="form-grid">
          <div class="field">
            <label for="aff-dep">Çıkış Şehri</label>
            <select id="aff-dep"></select>
          </div>
          <div class="field">
            <label for="aff-budget">Maksimum Bütçe (TL)</label>
            <input id="aff-budget" type="number" min="1000" step="500" value="25000" />
          </div>
          <div class="field">
            <label for="aff-days">Gün Sayısı</label>
            <input id="aff-days" type="number" min="1" max="30" value="3" />
          </div>
          <div class="field">
            <label for="aff-travelers">Kişi Sayısı</label>
            <input id="aff-travelers" type="number" min="1" max="20" value="2" />
          </div>
          <div class="field">
            <label for="aff-tier">Bütçe Seviyesi</label>
            <select id="aff-tier">
              <option value="ekonomik" selected>Ekonomik</option>
              <option value="orta">Orta</option>
              <option value="luks">Lüks</option>
            </select>
          </div>
          <div class="field">
            <label for="aff-season">Sezon</label>
            <select id="aff-season">
              <option value="dusuk">Düşük Sezon</option>
              <option value="normal" selected>Normal Sezon</option>
              <option value="yuksek">Yüksek Sezon</option>
            </select>
          </div>
          <div class="field">
            <label for="aff-scope">Bölge Filtresi</label>
            <select id="aff-scope">
              <option value="all" selected>Tüm Şehirler</option>
              <option value="domestic">Sadece Yurt İçi (81 İl)</option>
              <option value="abroad">Sadece Yurt Dışı</option>
              <option value="visa_free">Vizesiz Yurt Dışı</option>
            </select>
          </div>
        </div>
        <div class="actions-row">
          <button id="aff-search-btn" class="btn secondary" type="button">Uygun Şehirleri Bul</button>
        </div>
      </div>

      <div id="aff-results-card" class="card" style="display:none;"></div>
    </section>
  </main>

  <script>
    const state = {
      meta: null,
      currentPlan: null,
      selectedProvider: null,
      selectedTransportMode: null,
      selectedHotelName: null,
    };

    const TIME_SLOTS = ['09:30 (Sabah)', '13:00 (Öğle)', '15:30 (Öğleden Sonra)', '18:30 (Akşam)', '20:30 (Gece)'];

    function esc(str) {
      return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    function fmtTry(val) {
      return Math.round(Number(val || 0)).toLocaleString('tr-TR') + ' TL';
    }

    function fmtDual(val, plan) {
      const base = fmtTry(val);
      const code = (plan.city.currency || 'TRY').toUpperCase();
      if (code === 'TRY') return base;
      const rate = (plan.exchange_rates_try || {})[code];
      if (rate && rate > 0) {
        const conv = Math.round(Number(val) / rate).toLocaleString('tr-TR');
        return `${base} (~${conv} ${code})`;
      }
      return base;
    }

    function normalizeTr(str) {
      return String(str ?? '')
        .replace(/İ/g, 'i')
        .replace(/I/g, 'i')
        .replace(/ı/g, 'i')
        .replace(/[Şş]/g, 's')
        .replace(/[Ğğ]/g, 'g')
        .replace(/[Üü]/g, 'u')
        .replace(/[Öö]/g, 'o')
        .replace(/[Çç]/g, 'c')
        .trim()
        .toLowerCase();
    }

    function escapeCssUrl(url) {
      return String(url ?? '').replace(/'/g, '%27').replace(/"/g, '%22');
    }

    function showAlert(msg, type = 'error') {
      const box = document.getElementById('global-alert');
      if (!msg) {
        box.className = 'alert';
        box.textContent = '';
        return;
      }
      box.className = `alert show ${type}`;
      box.textContent = msg;
    }

    function populateCitySelects(filterText = '') {
      if (!state.meta) return;
      const destSel = document.getElementById('dest-city');
      const prevVal = destSel.value || 'kapadokya';
      const q = normalizeTr(filterText);
      const filtered = state.meta.cities.filter(c => {
        if (!q) return true;
        const plateStr = c.plate ? String(c.plate).padStart(2, '0') : '';
        return (
          normalizeTr(c.name).includes(q) ||
          normalizeTr(c.country).includes(q) ||
          normalizeTr(c.id).includes(q) ||
          (plateStr && (plateStr === q || String(c.plate) === q))
        );
      });
      const featured = filtered.filter(c => c.featured);
      const domestic = filtered.filter(c => c.is_domestic && !c.featured);
      const abroad = filtered.filter(c => !c.is_domestic && !c.featured);

      let html = '';
      if (featured.length) {
        html += '<optgroup label="Öne Çıkan Destinasyonlar">' +
          featured.map(c => `<option value="${esc(c.id)}">${esc(c.name)} (${esc(c.country)})</option>`).join('') +
          '</optgroup>';
      }
      if (domestic.length) {
        html += '<optgroup label="Türkiye İlleri">' +
          domestic.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('') +
          '</optgroup>';
      }
      if (abroad.length) {
        html += '<optgroup label="Diğer Yurt Dışı">' +
          abroad.map(c => `<option value="${esc(c.id)}">${esc(c.name)} (${esc(c.country)})</option>`).join('') +
          '</optgroup>';
      }
      destSel.innerHTML = html || '<option value="">Eşleşen şehir yok</option>';
      if ([...destSel.options].some(o => o.value === prevVal)) {
        destSel.value = prevVal;
      }
    }

    async function loadMeta() {
      const resp = await fetch('/api/meta');
      const data = await resp.json();
      state.meta = data;
      const depHtml = data.departure_cities.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
      document.getElementById('dep-city').innerHTML = depHtml;
      document.getElementById('aff-dep').innerHTML = depHtml;
      document.getElementById('dep-city').value = 'İstanbul';
      document.getElementById('aff-dep').value = 'İstanbul';
      populateCitySelects();
      document.getElementById('dest-city').value = 'kapadokya';
    }

    function getSelectedInterests() {
      return [...document.querySelectorAll('#interest-chips .chip.active')].map(el => el.dataset.val);
    }

    async function generatePlan(overrideProvider = null, overrideMode = null, overrideHotel = null) {
      showAlert('');
      const btn = document.getElementById('plan-submit-btn');
      btn.disabled = true;
      btn.textContent = 'Plan Hazırlanıyor...';

      try {
        const body = {
          departure_city: document.getElementById('dep-city').value,
          destination_id: document.getElementById('dest-city').value,
          days: Number(document.getElementById('days-input').value || 3),
          travelers: Number(document.getElementById('travelers-input').value || 2),
          budget_tier: document.getElementById('tier-select').value,
          season: document.getElementById('season-select').value,
          max_budget_try: document.getElementById('max-budget-input').value || null,
          max_entry_fee_try: document.getElementById('max-fee-input').value || null,
          interests: getSelectedInterests(),
          round_trip: document.getElementById('round-trip-check').checked,
          use_live_data: document.getElementById('live-data-check').checked,
          preferred_provider: overrideProvider,
          preferred_transport: overrideMode,
          preferred_hotel_name: overrideHotel,
        };

        const resp = await fetch('/api/plan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        const data = await resp.json();
        if (!resp.ok) {
          showAlert(data.error || 'Plan oluşturulurken hata oluştu.');
          return;
        }
        state.currentPlan = data;
        state.selectedProvider = data.transport.provider;
        state.selectedTransportMode = data.transport.mode;
        state.selectedHotelName = data.hotel.name;
        renderPlan(data);
      } catch (err) {
        showAlert('Sunucuya bağlanılamadı: ' + err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = 'Akıllı Gezi Planı Oluştur';
      }
    }

    function renderPlan(plan) {
      document.getElementById('plan-result').style.display = 'block';
      const hero = document.getElementById('hero-box');
      if (plan.city.image_url) {
        hero.style.backgroundImage = `linear-gradient(135deg, rgba(15,23,42,0.78), rgba(15,118,110,0.72)), url('${escapeCssUrl(plan.city.image_url)}')`;
      } else {
        hero.style.backgroundImage = 'linear-gradient(135deg, #1d4ed8, #0f766e)';
      }
      const nights = Math.max(0, plan.request.days - 1);
      hero.innerHTML = `
        <h2>${esc(plan.city.name)}, ${esc(plan.city.country)}</h2>
        <p>${esc(plan.city.description)}</p>
        <div class="badges">
          <span class="badge">${esc(plan.transport.departure_city)} Çıkışlı</span>
          <span class="badge">${plan.request.days} Gün / ${nights} Gece</span>
          <span class="badge">${plan.request.travelers} Kişi</span>
          <span class="badge">${esc(plan.request.budget_tier.toUpperCase())} Seviye</span>
          <span class="badge">${plan.city.visa_required ? 'Vize Gerekli' : 'Vizesiz / Yurt İçi'}</span>
        </div>
      `;

      const b = plan.budget;
      const t = plan.transport;
      const h = plan.hotel;
      const w = plan.weather;

      const weatherCard = w ? `
        <div class="card">
          <h2>Güncel Hava Durumu (Canlı)</h2>
          <div class="big-num" style="color:#0f766e">${w.temperature_c.toFixed(1)}°C</div>
          <div><strong>${esc(w.condition_tr)}</strong></div>
          <div class="muted">3 günlük: ${w.min_temp_c.toFixed(1)}°C – ${w.max_temp_c.toFixed(1)}°C • Rüzgar ${w.wind_kmh.toFixed(1)} km/sa</div>
          ${w.clothing_advice ? `<div class="advice">${esc(w.clothing_advice)}</div>` : ''}
        </div>` : `
        <div class="card">
          <h2>Hava Durumu</h2>
          <div class="muted">Canlı hava durumu devre dışı veya çevrimdışı modda.</div>
          <div class="advice">En iyi sezonlar: ${esc((plan.city.best_seasons || []).join(', ') || 'İlkbahar / Sonbahar')}</div>
        </div>`;

      const hotelThumb = h.image_url
        ? `<img src="${esc(h.image_url)}" alt="${esc(h.name)}" referrerpolicy="no-referrer" onerror="this.style.display='none'" style="width:100%;height:96px;object-fit:cover;border-radius:10px;margin-bottom:8px;" />`
        : '';

      const rates = plan.exchange_rates_try || {};
      const rateChips = ['EUR', 'USD']
        .filter(code => rates[code] > 0)
        .map(code => `1 ${code} = ${Number(rates[code]).toFixed(2)} TL`)
        .join(' • ');

      document.getElementById('summary-cards').innerHTML = `
        <div class="card">
          <h2>Toplam Bütçe</h2>
          <div class="big-num">${esc(fmtDual(b.total_try, plan))}</div>
          <div class="muted">Kişi başı: ${esc(fmtDual(b.per_person_try, plan))}</div>
          <div class="muted">Günlük ort.: ${esc(fmtDual(b.daily_average_try, plan))}</div>
          ${rateChips ? `<div class="muted" style="margin-top:6px;">Kur: ${esc(rateChips)}</div>` : ''}
        </div>
        <div class="card">
          <h2>Seçilen Ulaşım</h2>
          <div><strong>${esc(t.mode_label)}</strong> — ${esc(t.provider)}</div>
          <div class="muted">${t.one_way_duration_hours.toFixed(1)} sa • ${t.distance_km} km • ${esc(fmtTry(t.total_cost_try))}</div>
          <div class="muted">${esc(t.details || t.source)}</div>
        </div>
        <div class="card">
          <h2>Seçilen Otel</h2>
          ${hotelThumb}
          <div><strong>${esc(h.name)}</strong> (${h.rating.toFixed(1)}/5)</div>
          <div class="muted">${esc(h.district)} • Gecelik ${esc(fmtTry(h.nightly_price_try))}</div>
          <div class="muted">${h.breakfast_included ? 'Kahvaltı Dahil' : 'Kahvaltı Hariç'} • ${esc(h.source)}</div>
        </div>
        ${weatherCard}
      `;

      renderBudgetChart(plan);
      renderTransportTable(plan);
      renderHotelsTable(plan);
      renderDailyPlans(plan);
      renderDishesAndTips(plan);
    }

    function renderBudgetChart(plan) {
      const b = plan.budget;
      const items = [
        ['Ulaşım', b.transport_try, '#2563eb'],
        ['Konaklama', b.accommodation_try, '#0d9488'],
        ['Yeme & İçme', b.food_try, '#f59e0b'],
        ['Müze & Aktiviteler', b.activities_try, '#8b5cf6'],
        ['Şehir İçi Ulaşım', b.local_transport_try, '#64748b'],
        ['Beklenmedik (%10)', b.contingency_try, '#ec4899'],
      ];
      const total = b.total_try > 0 ? b.total_try : 1;

      const radius = 78;
      const circumference = 2 * Math.PI * radius;
      let offset = 0;
      const segments = items.map(([label, val, color]) => {
        const frac = val / total;
        const dash = frac * circumference;
        const seg = `<circle cx="105" cy="105" r="${radius}" fill="transparent" stroke="${color}" stroke-width="26" stroke-dasharray="${dash.toFixed(2)} ${(circumference - dash).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 105 105)"><title>${esc(label)}: ${esc(fmtTry(val))}</title></circle>`;
        offset += dash;
        return seg;
      }).join('');

      const bars = items.map(([label, val, color]) => {
        const pct = (val / total) * 100;
        return `
          <div class="bar-row">
            <div class="bar-label">
              <span><span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${color};margin-right:6px;"></span>${esc(label)}</span>
              <strong>${esc(fmtTry(val))} (${pct.toFixed(0)}%)</strong>
            </div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct.toFixed(1)}%;background:${color};"></div></div>
          </div>`;
      }).join('');

      let budgetStatusHtml = '';
      if (b.max_budget_try !== null && b.max_budget_try !== undefined) {
        if (b.is_within_budget) {
          budgetStatusHtml = `<div class="advice" style="margin-top:12px;">Hedef bütçenize (${esc(fmtTry(b.max_budget_try))}) uygun — ${esc(fmtTry(b.budget_difference_try))} bütçe payınız kalıyor.</div>`;
        } else {
          budgetStatusHtml = `<div class="alert show error" style="margin-top:12px;margin-bottom:0;">Hedef bütçenizi (${esc(fmtTry(b.max_budget_try))}) ${esc(fmtTry(Math.abs(b.budget_difference_try)))} aşıyor.</div>`;
        }
      }

      document.getElementById('budget-section').innerHTML = `
        <h2>Bütçe Dağılım Grafiği ve Rapor Dışa Aktarma</h2>
        <div class="budget-chart-wrap">
          <div style="text-align:center;">
            <svg width="210" height="210" viewBox="0 0 210 210" aria-label="Bütçe Dağılım Grafiği">
              <circle cx="105" cy="105" r="${radius}" fill="transparent" stroke="#e2e8f0" stroke-width="26"></circle>
              ${segments}
              <text x="105" y="100" text-anchor="middle" font-size="12" fill="#64748b" font-weight="600">TOPLAM</text>
              <text x="105" y="120" text-anchor="middle" font-size="14" fill="#0f172a" font-weight="700">${esc(fmtTry(b.total_try))}</text>
            </svg>
          </div>
          <div>${bars}</div>
        </div>
        ${budgetStatusHtml}
        <div class="actions-row">
          <a id="download-html-btn" class="btn" href="/api/export/html?plan_id=${encodeURIComponent(plan.plan_id)}" download>HTML Raporu İndir</a>
          <a id="download-md-btn" class="btn secondary" href="/api/export/md?plan_id=${encodeURIComponent(plan.plan_id)}" download>Markdown Raporu İndir</a>
          <button id="save-output-btn" class="btn outline" type="button">output/ Klasörüne Kaydet</button>
          <span id="save-output-msg" class="muted"></span>
        </div>
      `;

      async function downloadStatelessReport(fmt, ext) {
        const resp = await fetch('/api/export/' + fmt, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            plan_id: plan.plan_id,
            departure_city: plan.request.departure_city,
            destination_id: plan.request.destination_id,
            days: plan.request.days,
            travelers: plan.request.travelers,
            budget_tier: plan.request.budget_tier,
            season: plan.request.season,
            interests: plan.request.interests,
            max_budget_try: plan.request.max_budget_try,
            round_trip: plan.request.round_trip,
            preferred_provider: plan.transport.provider,
            preferred_transport: plan.transport.mode,
            preferred_hotel_name: plan.hotel.name,
            use_live_data: document.getElementById('live-data-check').checked,
          }),
        });
        if (!resp.ok) return;
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${plan.city.id}_${plan.request.days}gun.${ext}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }

      document.getElementById('download-html-btn').addEventListener('click', (e) => {
        e.preventDefault();
        downloadStatelessReport('html', 'html').catch(err => showAlert('İndirme hatası: ' + err.message));
      });
      document.getElementById('download-md-btn').addEventListener('click', (e) => {
        e.preventDefault();
        downloadStatelessReport('md', 'md').catch(err => showAlert('İndirme hatası: ' + err.message));
      });

      document.getElementById('save-output-btn').addEventListener('click', async () => {
        const msg = document.getElementById('save-output-msg');
        msg.textContent = 'Kaydediliyor...';
        try {
          const resp = await fetch('/api/save', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ plan_id: plan.plan_id }),
          });
          const resData = await resp.json();
          if (!resp.ok) {
            msg.textContent = resData.error || 'Kaydetme hatası.';
            return;
          }
          msg.textContent = 'Kaydedildi: ' + Object.values(resData.saved || {}).join(' | ');
        } catch (err) {
          msg.textContent = 'Hata: ' + err.message;
        }
      });
    }

    async function searchAffordableCities() {
      showAlert('');
      const btn = document.getElementById('aff-search-btn');
      btn.disabled = true;
      btn.textContent = 'Şehirler Taranıyor...';

      try {
        const payload = {
          departure_city: document.getElementById('aff-dep').value,
          max_budget_try: Number(document.getElementById('aff-budget').value || 25000),
          days: Number(document.getElementById('aff-days').value || 3),
          travelers: Number(document.getElementById('aff-travelers').value || 2),
          budget_tier: document.getElementById('aff-tier').value,
          season: document.getElementById('aff-season').value,
          scope: document.getElementById('aff-scope').value,
          round_trip: true,
        };
        const resp = await fetch('/api/affordable', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (!resp.ok) {
          showAlert(data.error || 'Arama sırasında hata oluştu.');
          return;
        }

        const card = document.getElementById('aff-results-card');
        card.style.display = 'block';
        if (!data.results || data.results.length === 0) {
          card.innerHTML = '<h2>Sonuç Bulunamadı</h2><p class="muted">Belirtilen bütçeye uygun şehir bulunamadı. Bütçeyi artırabilir veya gün/seviye ayarını değiştirebilirsiniz.</p>';
          return;
        }

        const cardsHtml = data.results.slice(0, 24).map(opt => `
          <div class="affordable-card">
            <div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <strong>${esc(opt.city_name)}</strong>
                <span class="tag">${esc(opt.country)}</span>
              </div>
              <div class="big-num" style="font-size:1.3rem;">${esc(fmtTry(opt.total_try))}</div>
              <div class="muted">Kalan bütçe: <strong>${esc(fmtTry(opt.remaining_budget_try))}</strong></div>
              <div class="muted">Ulaşım: ${esc(opt.transport_provider)}</div>
              <div class="muted">Otel: ${esc(opt.hotel_name)}</div>
              <div class="muted" style="margin-top:4px;">Lezzetler: ${esc((opt.local_dishes || []).join(', '))}</div>
            </div>
            <button class="btn plan-this-btn" type="button" data-city="${esc(opt.city_id)}">Bu Şehri Planla →</button>
          </div>
        `).join('');

        card.innerHTML = `
          <h2>Bütçenize Uygun ${data.count} Şehir Bulundu</h2>
          <div class="affordable-grid">${cardsHtml}</div>
        `;

        card.querySelectorAll('.plan-this-btn').forEach(b => {
          b.addEventListener('click', () => {
            document.getElementById('dep-city').value = payload.departure_city;
            document.getElementById('dest-filter').value = '';
            populateCitySelects('');
            document.getElementById('dest-city').value = b.dataset.city;
            document.getElementById('days-input').value = payload.days;
            document.getElementById('travelers-input').value = payload.travelers;
            document.getElementById('tier-select').value = payload.budget_tier;
            document.getElementById('season-select').value = payload.season;
            document.getElementById('max-budget-input').value = payload.max_budget_try;

            document.querySelectorAll('.tab-btn').forEach(tb => tb.classList.remove('active'));
            document.querySelectorAll('.tab-panel').forEach(tp => tp.classList.remove('active'));
            document.querySelector('.tab-btn[data-tab="planner"]').classList.add('active');
            document.getElementById('tab-planner').classList.add('active');
            generatePlan(null, null, null);
          });
        });
      } catch (err) {
        showAlert('Bütçe araması başarısız: ' + err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = 'Uygun Şehirleri Bul';
      }
    }

    function renderTransportTable(plan) {
      const rows = (plan.all_transport_options || []).map(o => {
        const selected = o.provider === plan.transport.provider && o.mode === plan.transport.mode;
        const detailHtml = o.details ? `<div class="muted" style="font-size:0.78rem;">${esc(o.details)}</div>` : '';
        return `
          <tr class="selectable ${selected ? 'selected-row' : ''}" data-provider="${esc(o.provider)}" data-mode="${esc(o.mode)}">
            <td>${esc(o.mode_label)}</td>
            <td><strong>${esc(o.provider)}</strong> ${selected ? '<span class="pill">Seçili</span>' : ''}${detailHtml}</td>
            <td>${o.one_way_duration_hours.toFixed(1)} sa</td>
            <td style="text-align:right">${esc(fmtTry(o.one_way_per_person_try))}</td>
            <td style="text-align:right"><strong>${esc(fmtTry(o.total_cost_try))}</strong></td>
          </tr>`;
      }).join('');

      const links = plan.links || {};
      const obiletBtn = links.obilet ? `<a class="btn danger" href="${esc(links.obilet)}" target="_blank" rel="noopener">Obilet'te Gör</a>` : '';
      document.getElementById('transport-section').innerHTML = `
        <h2>Ulaşım & Firma Seçimi (Tıklayarak Değiştir)</h2>
        <table>
          <thead><tr><th>Tür</th><th>Firma</th><th>Süre</th><th style="text-align:right">Tek Yön</th><th style="text-align:right">Toplam</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        <div class="actions-row">
          <a class="btn" href="${esc(links.google_flights || '#')}" target="_blank" rel="noopener">Google Flights</a>
          ${obiletBtn}
        </div>
      `;

      document.querySelectorAll('#transport-section tr.selectable').forEach(tr => {
        tr.addEventListener('click', () => {
          generatePlan(tr.dataset.provider, tr.dataset.mode, state.selectedHotelName);
        });
      });
    }

    function renderHotelsTable(plan) {
      const rows = (plan.alternative_hotels || []).slice(0, 10).map(h => {
        const selected = h.name === plan.hotel.name;
        return `
          <tr class="selectable ${selected ? 'selected-row' : ''}" data-hotel="${esc(h.name)}">
            <td><strong>${esc(h.name)}</strong> ${selected ? '<span class="pill">Seçili</span>' : ''}</td>
            <td><span class="tag">${esc(h.tier)}</span></td>
            <td>${esc(h.district)}</td>
            <td>${h.rating.toFixed(1)}</td>
            <td style="text-align:right"><strong>${esc(fmtTry(h.nightly_price_try))}</strong></td>
          </tr>`;
      }).join('');

      const links = plan.links || {};
      document.getElementById('hotels-section').innerHTML = `
        <h2>Konaklama Seçimi (${esc(plan.hotel.source)})</h2>
        <table>
          <thead><tr><th>Otel</th><th>Seviye</th><th>Bölge</th><th>Puan</th><th style="text-align:right">Gecelik</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
        <div class="actions-row">
          <a class="btn secondary" href="${esc(links.google_hotels || '#')}" target="_blank" rel="noopener">Google Hotels'te Gör</a>
        </div>
      `;

      document.querySelectorAll('#hotels-section tr.selectable').forEach(tr => {
        tr.addEventListener('click', () => {
          generatePlan(state.selectedProvider, state.selectedTransportMode, tr.dataset.hotel);
        });
      });
    }

    function renderDailyPlans(plan) {
      const summary = plan.route_summary;
      const summaryBanner = summary ? `
        <div class="card" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:16px 22px;">
          <h2 style="margin:0;">Detaylı Günlük Gezi Rotası</h2>
          <div class="muted" style="font-weight:600;">
            ${summary.days} Gün • ${summary.total_attractions} Mekan • ${summary.total_hours.toFixed(1)} Saat • ~${summary.total_route_distance_km.toFixed(1)} km Rota
          </div>
        </div>` : '';
      const html = summaryBanner + (plan.daily_plans || []).map(day => {
        const placesHtml = (day.attractions || []).map((p, idx) => {
          const slot = TIME_SLOTS[idx % TIME_SLOTS.length];
          const fee = p.entry_fee_try === 0 ? 'Ücretsiz' : fmtTry(p.entry_fee_try);
          const mapUrl = `https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lon}`;
          const imgTag = p.image_url
            ? `<img class="place-img" src="${esc(p.image_url)}" alt="${esc(p.name)}" referrerpolicy="no-referrer" onerror="this.style.display='none'" />`
            : '<div class="place-img placeholder">🗺️</div>';
          return `
            <div class="place-card">
              ${imgTag}
              <div class="place-body">
                <div class="muted" style="font-weight:700;color:#0f766e;">${esc(slot)}</div>
                <h4>${esc(p.name)} <span class="tag">${esc(p.category)}</span></h4>
                <div class="muted">★ ${p.rating.toFixed(1)} • ${esc(p.district)} • ${p.duration_hours.toFixed(1)} sa • ${esc(fee)}</div>
                <p style="margin:6px 0 8px;font-size:0.9rem;color:#334155;">${esc(p.description)}</p>
                <a href="${esc(mapUrl)}" target="_blank" rel="noopener" style="font-size:0.84rem;font-weight:600;color:#2563eb;text-decoration:none;">Google Maps'te Konumu Gör →</a>
              </div>
            </div>`;
        }).join('');

        return `
          <div class="day-card">
            <div class="day-header">
              <h3>${day.day_number}. Gün — ${esc(day.theme)}</h3>
              <span class="muted">⏱️ ${day.estimated_hours.toFixed(1)} saat • 📍 ~${day.route_distance_km.toFixed(1)} km • 🎟️ ${esc(fmtTry(day.estimated_activity_cost_try))}</span>
            </div>
            ${placesHtml}
            ${day.meals_suggestion ? `<div class="day-note">🍽️ <strong>Yeme & İçme:</strong> ${esc(day.meals_suggestion)}</div>` : ''}
            ${day.schedule_notes ? `<div class="day-note">💡 <strong>Günün İpucu:</strong> ${esc(day.schedule_notes)}</div>` : ''}
          </div>`;
      }).join('');
      document.getElementById('daily-routes-section').innerHTML = html;
    }

    function renderDishesAndTips(plan) {
      const dishes = plan.city.local_dishes || [];
      document.getElementById('dishes-section').innerHTML = `
        <h2>Ne Yenir? (${esc(plan.city.name)} Yöresel Lezzetleri)</h2>
        <div>${dishes.map(d => `<span class="dish-chip">🍴 ${esc(d)}</span>`).join('')}</div>
      `;
      const tips = [...(plan.budget.savings_tips || []), ...(plan.city.travel_tips || [])];
      document.getElementById('tips-section').innerHTML = `
        <h2>Bütçe Önerileri & Seyahat İpuçları</h2>
        <ul>${tips.map(t => `<li>${esc(t)}</li>`).join('')}</ul>
      `;
    }

    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
      });
    });

    document.querySelectorAll('#interest-chips .chip').forEach(chip => {
      chip.addEventListener('click', () => chip.classList.toggle('active'));
    });

    document.getElementById('dest-filter').addEventListener('input', (e) => {
      populateCitySelects(e.target.value);
    });

    document.getElementById('plan-submit-btn').addEventListener('click', () => {
      generatePlan(null, null, null);
    });

    document.getElementById('aff-search-btn').addEventListener('click', () => {
      searchAffordableCities();
    });

    loadMeta().catch(err => showAlert('Başlangıç verileri yüklenemedi: ' + err.message));
  </script>
</body>
</html>
"""


class TravelWebHTTPServer(ThreadingHTTPServer):
    """Uygulama servisini ve son üretilen plan önbelleğini tutan HTTP sunucusu."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: TripPlanService,
    ) -> None:
        self.service = service
        self.plan_cache: OrderedDict[str, TripPlan] = OrderedDict()
        self.cache_lock = threading.Lock()
        super().__init__(server_address, TravelWebRequestHandler)

    def store_plan(self, plan: TripPlan) -> str:
        plan_id = uuid.uuid4().hex[:12]
        with self.cache_lock:
            self.plan_cache[plan_id] = plan
            while len(self.plan_cache) > 30:
                self.plan_cache.popitem(last=False)
        return plan_id

    def get_plan(self, plan_id: str) -> Optional[TripPlan]:
        with self.cache_lock:
            return self.plan_cache.get(plan_id)


class TravelWebRequestHandler(BaseHTTPRequestHandler):
    """Web arayüzü sayfalarını ve JSON API uç noktalarını sunan işleyici."""

    server: TravelWebHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: Optional[dict[str, str]] = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("JSON gövdesi nesne (object) olmalıdır.")
        return data

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            html_bytes = _render_web_page().encode("utf-8")
            self._send_bytes(HTTPStatus.OK, html_bytes, "text/html; charset=utf-8")
            return

        if path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return

        if path == "/api/meta":
            service = self.server.service
            featured_ids = {c.id for c in service.repository.list_cities(featured_only=True)}
            all_cities = service.repository.list_cities()
            city_entries = []
            for c in all_cities:
                prov = service.repository.get_province_info(c.id) if c.is_domestic else None
                city_entries.append(
                    {
                        "id": c.id,
                        "name": c.name,
                        "country": c.country,
                        "is_domestic": c.is_domestic,
                        "featured": c.id in featured_ids,
                        "visa_required": c.visa_required,
                        "currency": c.currency,
                        "plate": prov.plate if prov is not None else None,
                    }
                )
            self._send_json(
                HTTPStatus.OK,
                {
                    "departure_cities": service.repository.departure_cities,
                    "categories": service.repository.list_categories(),
                    "exchange_rates_try": service.repository.exchange_rates_try,
                    "cities": city_entries,
                },
            )
            return

        if path in {"/api/export/html", "/api/export/md"}:
            query = parse_qs(parsed.query)
            plan_id = (query.get("plan_id") or [""])[0]
            plan = self.server.get_plan(plan_id)
            if plan is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Plan bulunamadı veya süresi doldu."})
                return
            if path.endswith("/html"):
                content = self.server.service.exporter.to_html(plan).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.OK,
                    content,
                    "text/html; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="{plan.city.id}_{plan.request.days}gun.html"'},
                )
            else:
                content = self.server.service.exporter.to_markdown(plan).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.OK,
                    content,
                    "text/markdown; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="{plan.city.id}_{plan.request.days}gun.md"'},
                )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Bilinmeyen uç nokta: {path}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            payload = self._read_json_body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Geçersiz JSON isteği: {exc}"})
            return

        try:
            if path == "/api/options":
                self._handle_options(payload)
            elif path == "/api/plan":
                self._handle_plan(payload)
            elif path == "/api/affordable":
                self._handle_affordable(payload)
            elif path == "/api/save":
                self._handle_save(payload)
            elif path in {"/api/export/html", "/api/export/md"}:
                self._handle_stateless_export(payload, fmt="html" if path.endswith("/html") else "md")
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Bilinmeyen uç nokta: {path}"})
        except (KeyError, ValueError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"Beklenmeyen sunucu hatası: {exc}"},
            )

    def _parse_optional_float(self, val: Any) -> Optional[float]:
        if val is None or val == "":
            return None
        return float(val)

    def _handle_options(self, payload: dict[str, Any]) -> None:
        bundle = self.server.service.get_city_options(
            departure_city=str(payload.get("departure_city", "İstanbul")),
            destination_id=str(payload.get("destination_id", "kapadokya")),
            days=int(payload.get("days", 3)),
            travelers=int(payload.get("travelers", 2)),
            budget_tier=BudgetTier(str(payload.get("budget_tier", "orta"))),
            season=Season(str(payload.get("season", "normal"))),
            round_trip=bool(payload.get("round_trip", True)),
            use_live_data=bool(payload.get("use_live_data", True)),
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "departure_city": bundle["departure_city"],
                "city_id": bundle["city"].id,
                "city_name": bundle["city"].name,
                "hotels_source": bundle["hotels_source"],
                "weather": _serialize_weather(bundle["weather"]),
                "transport_options": [_serialize_transport(o) for o in bundle["transport_options"]],
                "hotels": [_serialize_hotel(h) for h in bundle["hotels"]],
                "recommended_hotel": _serialize_hotel(bundle["recommended_hotel"]),
                "exchange_rates_try": bundle["exchange_rates_try"],
                "rates_is_live": bundle["rates_is_live"],
                "links": bundle["links"],
            },
        )

    def _build_plan_from_payload(self, payload: dict[str, Any]) -> TripPlan:
        pref_mode_raw = payload.get("preferred_transport")
        pref_mode = TransportMode(pref_mode_raw) if pref_mode_raw else None
        interests_raw = payload.get("interests") or []
        interests = [str(i) for i in interests_raw if str(i).strip()]

        request = TripRequest(
            departure_city=str(payload.get("departure_city", "İstanbul")),
            destination_id=str(payload.get("destination_id", "kapadokya")),
            days=int(payload.get("days", 3)),
            travelers=int(payload.get("travelers", 2)),
            budget_tier=BudgetTier(str(payload.get("budget_tier", "orta"))),
            preferred_transport=pref_mode,
            season=Season(str(payload.get("season", "normal"))),
            interests=interests,
            max_budget_try=self._parse_optional_float(payload.get("max_budget_try")),
            round_trip=bool(payload.get("round_trip", True)),
        )

        use_live = bool(payload.get("use_live_data", True))
        return self.server.service.create_trip_plan(
            request=request,
            preferred_provider=payload.get("preferred_provider") or None,
            preferred_hotel_name=payload.get("preferred_hotel_name") or None,
            max_entry_fee_try=self._parse_optional_float(payload.get("max_entry_fee_try")),
            use_live_data=use_live,
            enrich_media=use_live,
        )

    def _handle_plan(self, payload: dict[str, Any]) -> None:
        plan = self._build_plan_from_payload(payload)
        plan_id = self.server.store_plan(plan)
        self._send_json(HTTPStatus.OK, _serialize_plan(plan, plan_id, self.server.service))

    def _handle_stateless_export(self, payload: dict[str, Any], fmt: str) -> None:
        """Sunucu belleği sıfırlansa dahi (serverless) HTML veya Markdown raporu üretip döndürür."""
        plan_id = str(payload.get("plan_id") or "")
        plan = self.server.get_plan(plan_id) if plan_id else None
        if plan is None:
            plan = self._build_plan_from_payload(payload)

        if fmt == "html":
            content = self.server.service.exporter.to_html(plan).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                content,
                "text/html; charset=utf-8",
                {"Content-Disposition": f'attachment; filename="{plan.city.id}_{plan.request.days}gun.html"'},
            )
        else:
            content = self.server.service.exporter.to_markdown(plan).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                content,
                "text/markdown; charset=utf-8",
                {"Content-Disposition": f'attachment; filename="{plan.city.id}_{plan.request.days}gun.md"'},
            )

    def _handle_affordable(self, payload: dict[str, Any]) -> None:
        scope = str(payload.get("scope", "all"))
        domestic_only = True if scope == "domestic" else (False if scope in {"abroad", "visa_free"} else None)
        visa_free_only = scope == "visa_free"
        results = self.server.service.find_affordable_cities(
            departure_city=str(payload.get("departure_city", "İstanbul")),
            max_budget_try=float(payload.get("max_budget_try", 25000)),
            days=int(payload.get("days", 3)),
            travelers=int(payload.get("travelers", 2)),
            budget_tier=BudgetTier(str(payload.get("budget_tier", "ekonomik"))),
            season=Season(str(payload.get("season", "normal"))),
            round_trip=bool(payload.get("round_trip", True)),
            domestic_only=domestic_only,
            visa_free_only=visa_free_only,
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "count": len(results),
                "results": [_serialize_affordable(opt) for opt in results],
            },
        )

    def _handle_save(self, payload: dict[str, Any]) -> None:
        plan_id = str(payload.get("plan_id", ""))
        plan = self.server.get_plan(plan_id)
        if plan is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Kaydedilecek plan bulunamadı."})
            return
        saved = self.server.service.export_plan(plan)
        self._send_json(
            HTTPStatus.OK,
            {
                "saved": {k: str(v) for k, v in saved.items()},
            },
        )


def create_server(
    host: str = "127.0.0.1",
    port: int = 0,
    service: Optional[TripPlanService] = None,
) -> TravelWebHTTPServer:
    """Yerel web arayüzü HTTP sunucusu örneği oluşturur."""
    active_service = service or TripPlanService()
    return TravelWebHTTPServer((host, port), active_service)


def run_web_ui(
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = True,
    service: Optional[TripPlanService] = None,
) -> None:
    """Yerel veya bulut web sunucusunu başlatır; yerel modda port doluysa boş port seçer."""
    if os.environ.get("PORT"):
        server = create_server(host=host, port=port, service=service)
    else:
        try:
            server = create_server(host=host, port=port, service=service)
        except OSError:
            server = create_server(host=host, port=0, service=service)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    print(f"\nModern Web Arayüzü çalışıyor: {url}")
    print("Durdurmak için Ctrl+C tuşlarına basabilirsiniz.")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nWeb sunucusu kapatıldı.")
    finally:
        server.server_close()
