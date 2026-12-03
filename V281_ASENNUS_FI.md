# TALK2ME V2.8.1 – Workspace Navigation

Kohdeversio: V2.8.0 Widget Engine. Tämä on täydentävä päivitys, ei Live Tools Migration (V2.9.0).

## Muutokset
- Creator Studio: kuusi pääkohtaa (Overview, Community, Engagement, Widgets, Live Tools, Sponsors). Community ja Engagement sisältävät vaakasuuntaiset välilehdet.
- Creatorin omistaman yhteisön nimi yläpalkissa; peruspaketin yhteisönluonti rajoitettu yhteen myös palvelimen SQLite-kirjoitustransaktiossa. Rekisteröinti luo edelleen ensimmäisen yhteisön. Aiemmin luotuja yhteisöjä ei poisteta; usean yhteisön tilillä valitsin näkyy edelleen. Jäsenyys toisessa yhteisössä ei ole omistamista eikä kuluta omistusrajaa.
- Member: Join a community ja yhteisön valinta yläpalkissa. Creatorin New community ja Join a community -pikapainikkeet eivät näy. Discover on edelleen käytettävissä Creatorin tilivalikossa, ja olemassa olevien jäsenyyksien käyttöoikeudet säilyvät.
- Creator plan, mahdollinen Super Admin, sähköposti ja uloskirjautuminen tilivalikossa.
- Widget Library: seitsemän olemassa olevaa widgettiä kortteina, All widgets/Missions/Mini-games-suodattimet ja haku. Kortti avaa vain kyseisen widgetin asetukset, toiminnalliset painikkeet ja mahdollisen OBS-linkin. Olemassa olevat asetukset ja tokenit säilyvät. Pelien XP-logiikkaa ei muuteta.
- Kaikki asetukset ovat edelleen yhteisökohtaisia. Maksuliikennettä ei aktivoida. Live Toolsin nykyinen manuaalinen arvonta säilyy, uudet animaatiot tulevat erikseen V2.9.0:ssa.

## Asennus
1. Ota Railwayn SaaS-tietokannasta varmuuskopio ja GitHubin nykyisestä versiosta palautuspiste.
2. Varmista, että V2.8.0 on jo asennettu. Pura paketti ja kopioi PAIVITYS-kansion sisältö GitHub-repositoryyn nykyisten tiedostojen päälle. Älä poista muita tiedostoja tai tietokantaa.
3. Deploy Railwayhin normaalisti. Uusia ympäristömuuttujia, riippuvuuksia tai tietokantatauluja ei tarvita.
4. Tarkista /health: {"ok": true, "build": "2.8.1-workspace"}. Päivitä sivu tarvittaessa kovalla päivityksellä (Ctrl+F5).
5. Testaa Creatorin päävalikko, tilivalikko, Memberin liittymistoiminto, yhteisön vaihto, widgetin asetukset ja olemassa oleva OBS-linkki. Palvelin torjuu toisen yhteisön luomisen HTTP 409:llä.

## Testaus
57/57 varsinaista Python-unittest-testiä läpäisty; mukana kolme uutta testiä yhden yhteisön rajasta, rinnakkaisista luontipyynnöistä ja vanhojen yhteisöjen säilymisestä. Chromiumissa erillinen desktop- ja mobiilinavigaation sekä widget-gallerian testi läpäisty paikallisen API-sillan kautta. Uudessa selaintestissä ei JS-poikkeuksia. JS-syntaksi tarkistettu Node.js:llä. Vanhoja valinnaisia selaintestejä ei kaikkia ajettu; niissä voi olla vanhan navigaation selektoreita ja usean yhteisön luontiin perustuvia testifixtureita. Railway-tuotantodeployta tai oikeita OBS-lähetyksiä ei ole testattu tässä päivityksessä.
