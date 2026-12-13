"""[Aşama 2] Etkileşimli terminal kullanıcı arayüzü (CLI).

Bu modül Aşama 2 kapsamında `feature/rota-ve-arayuz` dalında geliştirilecektir.
"""

from __future__ import annotations


def run_cli() -> None:
    """Kullanıcıdan seyahat tercihlerini alıp tam gezi planı oluşturan ana akış.

    TODO (Aşama 2):
    - TravelDataRepository ile şehirleri ve çıkış noktalarını listele.
    - Kullanıcıdan çıkış şehri, hedef şehir, gün sayısı, kişi sayısı,
      bütçe seviyesi, ulaşım tercihi, sezon, ilgi alanları ve opsiyonel maksimum bütçe al.
    - TransportCalculator, TravelRecommender, RoutePlanner ve BudgetPlanner sınıflarını birleştir.
    - Sonucu ekranda düzenli bir özet olarak göster ve isteğe bağlı olarak
      TripExporter ile `output/` klasörüne Markdown/HTML rapor kaydet.
    """
    print("Akıllı Rota ve Seyahat Planlama Asistanı")
    print("Not: Etkileşimli CLI akışı Aşama 2 kapsamında tamamlanacaktır.")
