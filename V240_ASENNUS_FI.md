# TALK2ME V2.4.0 – Missions & Competitions

Päivitys on tarkoitettu V2.3.0 SaaS-versioon (talk2me-saas-beta), ei vanhaan Mybet-tuotantoon.

## Asennus
1. Ota SaaS-Volumesta varmuuskopio Railwaylla. Tallenna nykyinen GitHub-commit.
2. Pura ZIP. Lataa PAIVITYS-kansion tiedostot nykyisen repositoryn juureen; korvaa samannimiset. Uusi missions.py on pakollinen, ja uusi Dockerfile kopioi sen mukaan.
3. Commit changes ja anna Railwayn rakentaa uusi versio. Älä muuta Variables-asetuksia tai Volumea.
4. Avaa /health. Odotettu build: 2.4.0-missions. Päivitä selaimen välimuisti Ctrl+F5.
5. Avaa Creator Studio → Missions tai Competitions. Luo testitehtävä. Kirjaudu jäsenenä ja varmista XP sekä ranking. Kokeile viestiä myös neljällä aiemmin yhdistetyllä alustalla.

## Tehtävät
- Daily Check-in: kerran päivässä valitulla voimassaoloajalla.
- Weekly Poll: maanantai–sunnuntai UTC, yksi ääni käyttäjältä viikossa, tulokset äänestyksen jälkeen. Viikkokysely luodaan jokaiselle halutulle viikolle.
- Daily Quiz: yksi Creatorin laatima monivalintakysymys per valittu UTC-päivä, 2–6 vaihtoehtoa, yksi yritys, XP vain oikeasta vastauksesta. Ei Slot Triviaa, ei automaattista kysymyspankkia.
- Stream Hotkey: yksi päivä, Creator asettaa vähintään 4 merkin koodin, jonka jäsen syöttää sovellukseen. Ei automaattista chat-komennon tulkintaa.
- Custom Mission: päivittäinen itsekuittaus, ei ulkoisen tehtävän suorituksen automaattista todentamista.
- XP 0–500 per tehtävä. Tehtäväpisteet lisätään erillisenä missions-lähteenä xp_daily-tauluun ja samaan kuukausirankingiin. Alustakohtaisia viestipisteitä ja rajoja ei muuteta. Kertakirjaus ja XP-kirjaus ovat samassa SQLite-transaktiossa. Päivärajat UTC. Luotua tehtävää ei voi editoida; arkistointi säilyttää aiemmat pisteet. Standarditehtävän korvaaminen ei mahdollista toista palkintoa samalta päivältä/viikolta.

## Kilpailut
Creator julkaisee nimen, säännöt, osallistumisohjeen, palkinnon, päivät ja näkyvyyden. Jäsen voi lähettää yhden tekstimuotoisen ilmoittautumisen (esim. linkin). Private näkyy vain jäsenille; Public näkyy myös muille kirjautuneille TALK2ME-käyttäjille kilpailulistassa. Osallistuminen edellyttää tässä versiossa jäsenyyttä. Julkinen lista näkyy, kun käyttäjä on valinnut yhteisön; varsinainen Discover ja kaikille avoin liittyminen tulevat myöhemmin.
Creator sulkee kilpailun (tai odottaa päättymispäivää), avaa View entries, valitsee voittajan tai voittajat ja kuittaa palkinnon toimitetuksi. Jäsen näkee Your prizes -kohdassa tilan. Ei sähköposti-/push-ilmoituksia, automaattista maksua, automaattista arvontaa eikä tiedostolatausta kilpailuun. Palkinto ei automaattisesti lisää XP:tä.

## Tietokanta ja rajaukset
Lisätään viisi uutta taulua mission_defs, mission_claims, contest_defs, contest_entries, contest_winners. Nykyisiä tauluja, yhteisöjä, yhteyksiä, käyttäjiä tai OBS-linkkejä ei poisteta. V2.3.0:n activity.py, studio.py ja platform_db.py ovat muuttumattomat. Tehtävät käyttävät samaa tenant-tarkistusta kuin nykyiset ominaisuudet. Julkisten kilpailujen listaus näyttää vain aktiiviset public-kilpailut. Täydellistä tietoturva-auditointia tai ulkoisten API-yhteyksien live-testiä ei ole tehty.
Paluu V2.3.0:aan: palauta vanha koodicommit. Uudet taulut jäävät tietokantaan; ennen päivitystä otettu Volume-varmistus tarvitaan, jos haluat palauttaa myös tietokannan täsmälleen vanhaan tilaan. Tietokannan palautus hävittää sen jälkeen tallennetut uudet tiedot.
