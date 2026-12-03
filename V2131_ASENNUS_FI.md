# TALK2ME V2.13.1 – Widget Engine hotfix

Lähtöversio V2.13.0 Billing & Subscription Engine. V2.13.0:n billing.py:n `_ensure(c, aid)` korvasi perinnässä WidgetPlatformin `_ensure(c, tid, k)`-metodin. Creatorin GET/POST /api/communities/{id}/widgets palautti TypeErrorin vuoksi HTTP 500. Laskutuksen metodin nimi ja sen molemmat kutsukohdat on muutettu muotoon `_ensure_billing_account`. Widget Engineä ei muuteta. server.py:n build-tunniste päivitetty.

## Asennus
1. Ota tavallinen tietokantavarmuuskopio. Älä poista tai nollaa Railway-volumea.
2. Kopioi PAIVITYS-kansiosta billing.py ja server.py GitHub-repositoryn juureen vanhojen tiedostojen päälle. Testit ja ohjeet voi kopioida myös; niitä ei käytetä tuotannossa.
3. Deploy Railwayhin. Tarkista /health: {"ok":true,"build":"2.13.1-widget-hotfix"}.
4. Avaa Creator Studio → Widgets. Testaa ON/OFF ja hammasratas. Tarkista Creator Plan ja Memberin näkymä.

Ei tietokantamigraatiota, uusia ympäristömuuttujia, muutoksia käyttöliittymään, XP-saldoihin, asetuksiin, OBS-tunnisteisiin tai maksuliikenteeseen. Älä muuta BILLING_MODE-arvoa tätä korjausta varten.

## Testaus
V2.13.0: uusi HTTP-testi toisti virheen (500 / TypeError).
V2.13.1: 23/23 kohdennettua testiä läpäisty: neljä uutta koko BillingPlatform-pinon HTTP-integraatiotestiä, kuusi laskutustestiä, kahdeksan Widget Engine -testiä ja viisi Super Admin -testiä.
Komento: python -m unittest -v test_widget_billing2131 test_billing2130 test_widgets test_super_admin2120
Railwayn oikeaa ympäristöä ei ole tarkastettu; selain- tai kaikkia regressiotestejä ei ajettu. Jos virhe jatkuu, tarkista /health ja lähetä Railwayn Deploy Logs -virherivi, ilman tunnuksia tai avaimia.
