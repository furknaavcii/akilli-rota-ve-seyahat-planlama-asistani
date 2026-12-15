"""[Aşama 2] Etkileşimli terminal kullanıcı arayüzü (CLI)."""

from __future__ import annotations

from typing import Callable, Optional

from src.data_loader import normalize_text
from src.exporter import MODE_LABELS
from src.live_api import LiveTravelDataClient
from src.models import (
    BudgetTier,
    Season,
    TripPlan,
    TripRequest,
)
from src.planner import TripPlanService


def _format_try(amount: float) -> str:
    return f"{amount:,.0f} TL".replace(",", ".")


def _format_dual(amount_try: float, plan: TripPlan) -> str:
    base = _format_try(amount_try)
    code = plan.city.currency.upper()
    if code == "TRY":
        return base
    rate = plan.exchange_rates_try.get(code)
    if rate and rate > 0:
        converted = amount_try / rate
        return f"{base} (~{converted:,.0f} {code})".replace(",", ".")
    return base


def _print_banner(title: str) -> None:
    line = "=" * 72
    print(f"\n{line}")
    print(f"  {title}")
    print(line)


def _prompt_text(
    prompt: str,
    default: Optional[str] = None,
    input_fn: Callable[[str], str] = input,
) -> str:
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = input_fn(f"{prompt}{suffix}: ").strip()
        if raw:
            return raw
        if default is not None:
            return default
        print("Lütfen boş bırakmayınız.")


def _prompt_int(
    prompt: str,
    min_val: int,
    max_val: int,
    default: int,
    input_fn: Callable[[str], str] = input,
) -> int:
    while True:
        raw = input_fn(f"{prompt} [{default}]: ").strip()
        if not raw:
            return default
        try:
            val = int(raw)
        except ValueError:
            print(f"Lütfen {min_val} ile {max_val} arasında tam sayı giriniz.")
            continue
        if min_val <= val <= max_val:
            return val
        print(f"Değer {min_val} ile {max_val} arasında olmalıdır.")


def _parse_numeric_input(raw: str) -> float:
    """Türkçe binlik (25.000 / 25.000,50) ve noktalı ondalık (250.5) biçimlerini ayrıştırır."""
    cleaned = raw.strip().replace(" ", "")
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) > 1 and all(len(p) == 3 and p.isdigit() for p in parts[1:]):
            cleaned = "".join(parts)
    return float(cleaned)


def _prompt_float_optional(
    prompt: str,
    min_val: float = 1.0,
    input_fn: Callable[[str], str] = input,
) -> Optional[float]:
    while True:
        raw = input_fn(f"{prompt} [yok]: ").strip()
        if not raw:
            return None
        try:
            val = _parse_numeric_input(raw)
        except ValueError:
            print("Lütfen geçerli bir sayı giriniz veya boş bırakınız.")
            continue
        if val >= min_val:
            return val
        print(f"Değer en az {min_val:.0f} olmalıdır.")


def _prompt_yes_no(
    prompt: str,
    default: bool = True,
    input_fn: Callable[[str], str] = input,
) -> bool:
    hint = "E/h" if default else "e/H"
    while True:
        raw = normalize_text(input_fn(f"{prompt} ({hint}): "))
        if not raw:
            return default
        if raw in {"e", "evet", "y", "yes", "1"}:
            return True
        if raw in {"h", "hayir", "n", "no", "0"}:
            return False
        print("Lütfen 'E' (Evet) veya 'H' (Hayır) giriniz.")


def _prompt_choice(
    prompt: str,
    options: list[tuple[str, str]],
    default_key: str,
    input_fn: Callable[[str], str] = input,
) -> str:
    keys_str = "/".join(key for key, _ in options)
    for key, label in options:
        marker = " (varsayılan)" if key == default_key else ""
        print(f"  {key}) {label}{marker}")

    valid_keys = {normalize_text(k): k for k, _ in options}
    while True:
        raw = normalize_text(input_fn(f"{prompt} [{keys_str}] ({default_key}): "))
        if not raw:
            return default_key
        if raw in valid_keys:
            return valid_keys[raw]
        print(f"Geçersiz seçim. Seçenekler: {keys_str}")


def _list_destinations_view(service: TripPlanService) -> None:
    _print_banner("DESTEKLENEN ŞEHİRLER VE 81 İL")
    featured = service.repository.list_cities(featured_only=True)
    abroad = service.repository.list_cities(domestic_only=False)
    provinces = service.repository.list_provinces()

    print("\nÖne Çıkan Yurt İçi Destinasyonlar:")
    for city in [c for c in featured if c.is_domestic]:
        print(f"  - {city.name} (id: {city.id}) — {len(city.attractions)} mekan")

    print("\nYurt Dışı Destinasyonlar:")
    for city in abroad:
        visa = "Vize Gerekli" if city.visa_required else "Vizesiz"
        print(f"  - {city.name}, {city.country} (id: {city.id}, {city.currency}, {visa})")

    print(f"\nTürkiye'nin 81 İli (Plaka kodu ile de aranabilir — toplam {len(provinces)} il):")
    row_items: list[str] = []
    for prov in provinces:
        row_items.append(f"{prov.plate:02d}-{prov.name}")
        if len(row_items) == 4:
            print("  " + " | ".join(f"{item:<18}" for item in row_items))
            row_items = []
    if row_items:
        print("  " + " | ".join(f"{item:<18}" for item in row_items))


def _prompt_departure_city(
    service: TripPlanService,
    input_fn: Callable[[str], str] = input,
) -> str:
    while True:
        raw = _prompt_text("Çıkış şehri (İl adı veya plaka kodu)", default="İstanbul", input_fn=input_fn)
        try:
            return service.repository.resolve_departure_city(raw)
        except ValueError as exc:
            print(f"Hata: {exc}")


def _prompt_destination_city(
    service: TripPlanService,
    departure_city: str,
    input_fn: Callable[[str], str] = input,
) -> str:
    dep_prov = service.repository.get_province_info(departure_city)
    while True:
        raw = _prompt_text(
            "Hedef şehir (Örn: Kapadokya, Kars, Antalya, Roma, 36 veya 'liste')",
            default="Kapadokya",
            input_fn=input_fn,
        )
        if normalize_text(raw) == "liste":
            _list_destinations_view(service)
            continue
        try:
            city = service.repository.get_city(raw)
            dest_prov = service.repository.get_province_info(city.id) if city.is_domestic else None
            if dep_prov is not None and dest_prov is not None and dep_prov.id == dest_prov.id:
                print("Çıkış şehri ile hedef şehir aynı olamaz. Lütfen farklı bir şehir seçiniz.")
                continue
            return city.id
        except KeyError as exc:
            print(f"Hata: {exc}")


def _prompt_interests(input_fn: Callable[[str], str] = input) -> list[str]:
    print("\nİlgi Alanları (virgülle ayırabilirsiniz; boş bırakırsanız tümü eşit değerlendirilir):")
    print("  Seçenekler: tarih, doga, kultur, gastronomi, deniz, alisveris")
    raw = input_fn("İlgi alanlarınız: ").strip()
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _choose_transport_interactive(
    options: list,
    input_fn: Callable[[str], str] = input,
):
    print("\nMevcut Ulaşım & Firma Alternatifleri:")
    print(f"  {'No':<3} {'Tür':<12} {'Firma':<32} {'Süre':<8} {'Tek Yön/Kişi':<14} {'Toplam':<12} {'Not'}")
    print("  " + "-" * 100)
    for idx, opt in enumerate(options, start=1):
        mode_label = MODE_LABELS.get(opt.mode.value, opt.mode.value)
        print(
            f"  {idx:<3} {mode_label:<12} {opt.provider[:31]:<32} "
            f"{opt.one_way_duration_hours:<4.1f} sa  "
            f"{_format_try(opt.one_way_per_person_try):<14} "
            f"{_format_try(opt.total_cost_try):<12} {opt.details}"
        )
    chosen_idx = _prompt_int(
        "Tercih ettiğiniz ulaşım numarası",
        min_val=1,
        max_val=len(options),
        default=1,
        input_fn=input_fn,
    )
    return options[chosen_idx - 1]


def _choose_hotel_interactive(
    hotels: list,
    recommended,
    hotels_source: str,
    input_fn: Callable[[str], str] = input,
):
    print(f"\nKonaklama Seçenekleri ({hotels_source}):")
    display = hotels[:12]
    print(f"  {'No':<3} {'Otel Adı':<38} {'Seviye':<10} {'Bölge':<18} {'Puan':<6} {'Gecelik'}")
    print("  " + "-" * 92)
    default_idx = 1
    for idx, hotel in enumerate(display, start=1):
        star = " ★ÖNERİLEN" if hotel.name == recommended.name else ""
        if hotel.name == recommended.name:
            default_idx = idx
        name_col = f"{hotel.name}{star}"
        print(
            f"  {idx:<3} {name_col[:37]:<38} {hotel.tier.value:<10} "
            f"{hotel.district[:17]:<18} {hotel.rating:<5.1f}  {_format_try(hotel.nightly_price_try)}"
        )
    chosen_idx = _prompt_int(
        "Tercih ettiğiniz otel numarası",
        min_val=1,
        max_val=len(display),
        default=default_idx,
        input_fn=input_fn,
    )
    return display[chosen_idx - 1]


def _print_trip_plan_summary(plan: TripPlan) -> None:
    _print_banner(f"{plan.city.name.upper()}, {plan.city.country.upper()} — SEYAHAT PLANI")
    print(f"  {plan.city.description}")
    print(
        f"\n  Çıkış: {plan.transport.departure_city}  |  Süre: {plan.request.days} Gün "
        f"({max(0, plan.request.days - 1)} Gece)  |  Kişi: {plan.request.travelers}  |  "
        f"Seviye: {plan.request.budget_tier.value.capitalize()}"
    )
    print(f"  Vize Durumu: {'Gerekli' if plan.city.visa_required else 'Gerekmiyor / Yurt İçi'}")

    if plan.weather is not None:
        w = plan.weather
        print(
            f"\n[Canlı Hava Durumu] {w.temperature_c:.1f}°C • {w.condition_tr} • "
            f"Rüzgar: {w.wind_kmh:.1f} km/sa (3 günlük: {w.min_temp_c:.1f}°C–{w.max_temp_c:.1f}°C)"
        )
        if w.clothing_advice:
            print(f"  Kıyafet Önerisi: {w.clothing_advice}")

    t = plan.transport
    print(
        f"\n[Ulaşım] {MODE_LABELS.get(t.mode.value, t.mode.value)} — {t.provider} "
        f"({t.one_way_duration_hours:.1f} sa, {t.distance_km} km) -> {_format_try(t.total_cost_try)}"
    )
    if t.details:
        print(f"  Detay: {t.details}")

    h = plan.hotel
    print(
        f"[Konaklama] {h.name} ({h.tier.value}, {h.rating:.1f}/5, {h.district}) -> "
        f"Gecelik {_format_try(h.nightly_price_try)} ({'Kahvaltı Dahil' if h.breakfast_included else 'Kahvaltı Hariç'})"
    )

    print("\n[Günlük Gezi Rotası]")
    for day in plan.daily_plans:
        print(
            f"\n  {day.day_number}. Gün — {day.theme} "
            f"(~{day.estimated_hours:.1f} sa, Giriş: {_format_try(day.estimated_activity_cost_try)})"
        )
        for idx, place in enumerate(day.attractions, start=1):
            fee = "Ücretsiz" if place.entry_fee_try == 0 else _format_try(place.entry_fee_try)
            print(
                f"    {idx}. {place.name} [{place.category}] — "
                f"{place.duration_hours:.1f} sa, {fee} (★ {place.rating:.1f})"
            )
        if day.meals_suggestion:
            print(f"    Yemek: {day.meals_suggestion}")
        if day.schedule_notes:
            print(f"    İpucu: {day.schedule_notes}")

    if plan.city.local_dishes:
        print("\n[Yöresel Lezzetler] " + ", ".join(plan.city.local_dishes))

    b = plan.budget
    print("\n[Bütçe Dökümü]")
    print(f"  Ulaşım               : {_format_try(b.transport_try)}")
    print(f"  Konaklama            : {_format_try(b.accommodation_try)}")
    print(f"  Yeme & İçme          : {_format_try(b.food_try)}")
    print(f"  Müze & Aktiviteler   : {_format_try(b.activities_try)}")
    print(f"  Şehir İçi Ulaşım     : {_format_try(b.local_transport_try)}")
    print(f"  Beklenmedik Gider %10: {_format_try(b.contingency_try)}")
    print(f"  GENEL TOPLAM         : {_format_dual(b.total_try, plan)}")
    print(f"  Kişi Başı / Günlük   : {_format_dual(b.per_person_try, plan)} / {_format_dual(b.daily_average_try, plan)}")

    if b.max_budget_try is not None:
        status = (
            f"Bütçeye uygun ({_format_try(b.budget_difference_try)} kalan)"
            if b.is_within_budget
            else f"Bütçeyi {_format_try(abs(b.budget_difference_try))} aşıyor"
        )
        print(f"  Hedef Bütçe Durumu   : {status}")

    if b.savings_tips:
        print("\n[Öneriler & Tasarruf İpuçları]")
        for tip in b.savings_tips:
            print(f"  - {tip}")

    flights_url = LiveTravelDataClient.build_google_flights_url(
        t.departure_city, plan.city.name, days=plan.request.days
    )
    hotels_url = LiveTravelDataClient.build_google_hotels_url(plan.city.name)
    print("\n[Hızlı Bilet & Otel Linkleri]")
    print(f"  Google Flights : {flights_url}")
    print(f"  Google Hotels  : {hotels_url}")
    if plan.city.is_domestic:
        obilet_url = LiveTravelDataClient.build_obilet_bus_url(t.departure_city, plan.city.name)
        print(f"  Obilet Otobüs  : {obilet_url}")


def _plan_trip_flow(
    service: TripPlanService,
    input_fn: Callable[[str], str] = input,
    preselected_destination: Optional[str] = None,
    preselected_departure: Optional[str] = None,
    preselected_days: Optional[int] = None,
    preselected_travelers: Optional[int] = None,
    preselected_budget_tier: Optional[BudgetTier] = None,
    preselected_season: Optional[Season] = None,
    preselected_max_budget: Optional[float] = None,
) -> None:
    _print_banner("YENİ SEYAHAT PLANI OLUŞTUR")
    departure_city = (
        preselected_departure
        if preselected_departure is not None
        else _prompt_departure_city(service, input_fn=input_fn)
    )
    destination_id = (
        preselected_destination
        if preselected_destination is not None
        else _prompt_destination_city(service, departure_city, input_fn=input_fn)
    )
    days = (
        preselected_days
        if preselected_days is not None
        else _prompt_int("Seyahat süresi (gün, 1-30)", 1, 30, 3, input_fn=input_fn)
    )
    travelers = (
        preselected_travelers
        if preselected_travelers is not None
        else _prompt_int("Kişi sayısı (1-20)", 1, 20, 2, input_fn=input_fn)
    )

    if preselected_budget_tier is not None:
        budget_tier = preselected_budget_tier
    else:
        print("\nBütçe Seviyesi:")
        tier_key = _prompt_choice(
            "Seçiminiz",
            [("1", "Ekonomik"), ("2", "Orta"), ("3", "Lüks")],
            "2",
            input_fn=input_fn,
        )
        budget_tier = {"1": BudgetTier.EKONOMIK, "2": BudgetTier.ORTA, "3": BudgetTier.LUKS}[tier_key]

    if preselected_season is not None:
        season = preselected_season
    else:
        print("\nSeyahat Sezonu:")
        season_key = _prompt_choice(
            "Seçiminiz",
            [("1", "Düşük Sezon"), ("2", "Normal Sezon"), ("3", "Yüksek Sezon")],
            "2",
            input_fn=input_fn,
        )
        season = {"1": Season.DUSUK, "2": Season.NORMAL, "3": Season.YUKSEK}[season_key]

    round_trip = _prompt_yes_no("Gidiş-dönüş mü?", default=True, input_fn=input_fn)
    interests = _prompt_interests(input_fn=input_fn)
    max_budget_try = (
        preselected_max_budget
        if preselected_max_budget is not None
        else _prompt_float_optional("Maksimum toplam bütçe (TL)", min_val=500.0, input_fn=input_fn)
    )
    max_entry_fee = _prompt_float_optional(
        "Mekan başına maksimum giriş ücreti (TL)", min_val=0.0, input_fn=input_fn
    )
    use_live = _prompt_yes_no(
        "Canlı döviz, hava durumu ve gerçek otel/fotoğraf verisi çekilsin mi?",
        default=True,
        input_fn=input_fn,
    )

    print("\nSeçenekler hazırlanıyor...")
    options_bundle = service.get_city_options(
        departure_city=departure_city,
        destination_id=destination_id,
        days=days,
        travelers=travelers,
        budget_tier=budget_tier,
        season=season,
        round_trip=round_trip,
        use_live_data=use_live,
    )

    chosen_transport = _choose_transport_interactive(
        options_bundle["transport_options"], input_fn=input_fn
    )
    chosen_hotel = _choose_hotel_interactive(
        options_bundle["hotels"],
        options_bundle["recommended_hotel"],
        options_bundle["hotels_source"],
        input_fn=input_fn,
    )

    request = TripRequest(
        departure_city=departure_city,
        destination_id=destination_id,
        days=days,
        travelers=travelers,
        budget_tier=budget_tier,
        preferred_transport=chosen_transport.mode,
        season=season,
        interests=interests,
        max_budget_try=max_budget_try,
        round_trip=round_trip,
    )
    plan = service.create_trip_plan(
        request=request,
        preferred_provider=chosen_transport.provider,
        preferred_hotel_name=chosen_hotel.name,
        max_entry_fee_try=max_entry_fee,
        use_live_data=use_live,
        enrich_media=use_live,
        preloaded_options=options_bundle,
    )

    _print_trip_plan_summary(plan)

    if _prompt_yes_no("\nRaporu output/ klasörüne Markdown ve HTML olarak kaydetmek ister misiniz?", default=True, input_fn=input_fn):
        saved = service.export_plan(plan)
        print("Kaydedilen dosyalar:")
        for fmt, path in saved.items():
            print(f"  - {fmt.upper()}: {path}")


def _affordable_cities_flow(
    service: TripPlanService,
    input_fn: Callable[[str], str] = input,
) -> None:
    _print_banner("BÜTÇEME GÖRE ŞEHİR BUL")
    departure_city = _prompt_departure_city(service, input_fn=input_fn)
    max_budget = _prompt_float_optional("Maksimum toplam bütçe (TL)", min_val=1000.0, input_fn=input_fn)
    if max_budget is None:
        max_budget = 25000.0
    days = _prompt_int("Seyahat süresi (gün, 1-30)", 1, 30, 3, input_fn=input_fn)
    travelers = _prompt_int("Kişi sayısı (1-20)", 1, 20, 2, input_fn=input_fn)

    print("\nBütçe Seviyesi:")
    tier_key = _prompt_choice(
        "Seçiminiz",
        [("1", "Ekonomik"), ("2", "Orta"), ("3", "Lüks")],
        "1",
        input_fn=input_fn,
    )
    budget_tier = {"1": BudgetTier.EKONOMIK, "2": BudgetTier.ORTA, "3": BudgetTier.LUKS}[tier_key]

    print("\nSeyahat Sezonu:")
    season_key = _prompt_choice(
        "Seçiminiz",
        [("1", "Düşük Sezon"), ("2", "Normal Sezon"), ("3", "Yüksek Sezon")],
        "2",
        input_fn=input_fn,
    )
    season = {"1": Season.DUSUK, "2": Season.NORMAL, "3": Season.YUKSEK}[season_key]

    print("\nBölge Filtresi:")
    scope_key = _prompt_choice(
        "Seçiminiz",
        [("1", "Tümü"), ("2", "Sadece Yurt İçi"), ("3", "Sadece Yurt Dışı"), ("4", "Vizesiz Yurt Dışı")],
        "1",
        input_fn=input_fn,
    )
    domestic_only = True if scope_key == "2" else (False if scope_key in {"3", "4"} else None)
    visa_free_only = scope_key == "4"

    results = service.find_affordable_cities(
        departure_city=departure_city,
        max_budget_try=max_budget,
        days=days,
        travelers=travelers,
        budget_tier=budget_tier,
        season=season,
        domestic_only=domestic_only,
        visa_free_only=visa_free_only,
    )

    if not results:
        print(
            f"\n{departure_city} çıkışlı {days} gün / {travelers} kişi için "
            f"{_format_try(max_budget)} bütçesine sığan şehir bulunamadı."
        )
        return

    print(f"\nBütçenize uygun {len(results)} şehir bulundu (en uygun 15 tanesi):")
    shown = results[:15]
    print(f"  {'No':<3} {'Şehir':<28} {'Ülke':<12} {'Ulaşım':<18} {'Toplam':<12} {'Kalan Bütçe'}")
    print("  " + "-" * 86)
    for idx, opt in enumerate(shown, start=1):
        print(
            f"  {idx:<3} {opt.city.name[:27]:<28} {opt.city.country[:11]:<12} "
            f"{opt.transport.provider[:17]:<18} {_format_try(opt.budget.total_try):<12} "
            f"{_format_try(opt.remaining_budget_try)}"
        )

    if _prompt_yes_no("\nListeden bir şehir seçip tam gezi planı oluşturmak ister misiniz?", default=False, input_fn=input_fn):
        idx = _prompt_int("Şehir numarası", 1, len(shown), 1, input_fn=input_fn)
        chosen = shown[idx - 1]
        _plan_trip_flow(
            service,
            input_fn=input_fn,
            preselected_destination=chosen.city.id,
            preselected_departure=departure_city,
            preselected_days=days,
            preselected_travelers=travelers,
            preselected_budget_tier=budget_tier,
            preselected_season=season,
            preselected_max_budget=max_budget,
        )


def run_cli(
    service: Optional[TripPlanService] = None,
    input_fn: Callable[[str], str] = input,
) -> None:
    """Kullanıcıdan seyahat tercihlerini alıp tam gezi planı oluşturan terminal arayüzü."""
    active_service = service or TripPlanService()

    try:
        while True:
            _print_banner("AKILLI ROTA VE SEYAHAT PLANLAMA ASİSTANI (TERMİNAL)")
            print("  1) Yeni Seyahat Planı Oluştur (Adım Adım)")
            print("  2) Bütçeme Göre Şehir Bul")
            print("  3) Desteklenen 81 İl ve Yurt Dışı Şehirleri Listele")
            print("  0) Çıkış")

            choice = input_fn("\nSeçiminiz [1]: ").strip() or "1"
            if choice == "1":
                _plan_trip_flow(active_service, input_fn=input_fn)
            elif choice == "2":
                _affordable_cities_flow(active_service, input_fn=input_fn)
            elif choice == "3":
                _list_destinations_view(active_service)
            elif choice == "0":
                print("İyi yolculuklar dileriz!")
                break
            else:
                print("Geçersiz seçim. Lütfen 0-3 arasında bir seçenek giriniz.")
    except (KeyboardInterrupt, EOFError):
        print("\nÇıkış yapılıyor. İyi yolculuklar!")
