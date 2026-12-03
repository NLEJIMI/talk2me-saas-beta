# TALK2ME V2.5.0 — Workspace & Growth

## Asennus (V2.4.0 SaaS)
1. Varmuuskopioi nykyinen SaaS-Volume Railwayn Backups-välilehdellä ja merkitse nykyinen toimiva commit. Älä koske vanhaan Mybet-projektiin.
2. Pura ZIP. Lataa PAIVITYS-kansion sisältö nykyisen `talk2me-saas-beta`-repositoryn juureen, ei PAIVITYS-kansiota itsessään. Korvaa vanhat samannimiset tiedostot. Muut nykyiset tiedostot, erityisesti activity.py, studio.py, platform_db.py, missions.py, requirements.txt, logo/kuvat ja manifest, jätetään ennalleen.
3. Commit & Deploy. Ei uusia Variables-muuttujia. /health: `2.5.0-workspace`. Ctrl+F5.
4. Testaa ensin nykyinen Creator ja Member sekä neljän alustan XP. Testaa vasta sitten uusia toimintoja.

## Uusi rakenne
- Julkinen sivu: Sign in / Get started -modaalit, Creator/Member-valinta, nykyinen beta-koodi. Suunniteltu Creator-hinta €5.99/kk; Member on ilmainen. Maksupalvelua tai tilausporttia ei ole toteutettu, eikä mitään veloiteta.
- Creatorin Studio: Community Core (Overview, Brand & settings, Connections, Activity & XP, Ranking rewards, Missions, Competitions, Members), Extensions (Widgets, Live Tools & OBS), Account (Creator plan). Ei kirjautumisen jälkeisiä markkinointisloganeita.
- Member: yhteinen My communities -etusivu, Discover, yhteisön Home, Ranking, Missions, Contests, Profile. Home käyttää yhteisön oikeaa logoa/banneria ja dataa. Monthly / All time -ranking Home-näkymässä; palkinnot ovat vain kuukausikohtaisia. All-time sisältää nykyisen SaaS-tietokannan XP-historian, ei Mybetin vanhaa tietokantaa.
- Vanha manuaalinen giveaway toimii kuten ennen. Sen OBS-linkkiä ei muuteta.
- Valinnainen Last Button: oletuksena pois päältä. Creator Studiossa Widgets -> Enable Last Button, valitse palkinto 0–500 XP, Save widget, Start round. Aika 6h; jokainen painallus nollaa jäljellä olevan ajan kulloiseenkin intervalliin. Joka 100. painallus puolittaa intervallin (vähintään 60s). Sama käyttäjä ei voi painaa kahta kertaa peräkkäin. Ei XP-panoksia. Palkinto kirjataan kerran ajan umpeuduttua ensimmäisessä widgetin/overlayn/rankingin lukupyynnössä; XP:n päivämäärä on määräajan päivä. Jäsenyys tarkistetaan. Pysyvä oma OBS-URL, suositeltu 640×360. Vanhoja Blackjack-, Horse Race-, Cases-, Cards- ja Slot Machine -moottoreita ei ole siirretty tässä päivityksessä.

## Discover & henkilökohtaiset kutsut
Creator Studio -> Brand & settings -> Discovery & invitations. Molemmat asetukset oletuksena pois päältä. Julkinen yhteisö näkyy Discoverissa kirjautuneille ja sallii vapaan liittymisen. Yksityinen yhteisö vaatii edelleen kutsun. Aiemmat yksittäiset yhteisökutsut säilyvät. Julkiset kilpailut näkyvät Discoverissa, mutta osallistuminen edellyttää jäsenyyttä.

Kun henkilökohtaiset kutsut ovat käytössä, Member Home -> Invite friends -> Copy link. Linkki johtaa kirjautumiseen/rekisteröitymiseen ja erilliseen Accept invitation -vahvistukseen. Beta-koodi on edelleen pakollinen uusille käyttäjille. Kutsusta ei myönnetä XP:tä pelkästä liittymisestä. Kelvollisen palkinnon vaatimukset:
- Uusi käyttäjätili, luotu kutsulinkin luomisen jälkeen (enintään 24h vanha liittymishetkellä), ei aikaisempaa jäsenyyttä tai omaa kutsua.
- Kutsujalla ja kutsutulla on varmennettu, yksilöllinen linkitetty sometili; nykyinen identiteettivaraus estää saman alustatunnisteen siirtämisen uusille tileille.
- Vähintään 24h yhteisössä, 10 XP-kelpoista viestiä vähintään kahdella eri UTC-päivällä. Kutsuttu on edelleen jäsen.
- Enintään 5 hyväksyttävää uutta referral-liittymistä ja 5 palkintolunastusta kutsujaa ja yhteisöä kohden UTC-päivässä. Vanhemmat käyttäjätilit voivat liittyä kutsulla, mutta eivät tuota referral-palkintoa.
- Claim rewards kirjaa 100 XP per kelvollinen kutsu atomisesti. Tuplalunastukset estetään. Tämä on perustason anti-abuse, ei täydellinen multi-account/bot-farm -torjunta. Tunnusten sähköpostivahvistus ja salasanan palautus eivät vielä sisälly.

## Testit
38/38 Python-testiä; paikallinen Chromium-testisarja läpäisty. Selain käyttää API-siltaa oikeaan paikalliseen HTTP-palvelimeen ja väliaikaiseen SQLite-tietokantaan, koska testiympäristö estää selaimen normaalin verkkonavigoinnin. Ei tuotantodeploymentia eikä ulkoisten alustojen live-testiä. Uusi UI testattu 1440px ja 390px. Kuvien tilastot ovat testidataa; julkisen sivun puhelimet ovat HTML/CSS-esittelykuvia. Oikeiden asiakasyhteisöjen logot/bannerit tulevat Creatorin asetuksista.

Tietokantaan luodaan viisi uutta growth/widget-taulua. Ei vanhojen taulujen poistoja eikä integraatio-/XP-lähdekoodin korvaamista. Säilytä vanha Volume-backup ja commit rollbackia varten.
