# TALK2ME V2.12.0 – Super Admin & Commercial Control

Tämä on V2.11.1:n päälle asennettava SaaS-päivitys. Vanhan Mybet-tuotantoversion tietoja ei siirretä eikä sen tietokantaan yhdistetä. Nykyisen SaaS-version tilit, yhteisöt, XP, sponsorit, widgetit ja OBS-linkit säilyvät. Varmuuskopioi nykyinen SaaS-Volume ja tallenna viimeinen toimiva GitHub-commit ennen asennusta.

## Asennus
1. Pura ZIP. Kopioi PAIVITYS-kansion kaikki tiedostot nykyisen repositoryn juureen ja korvaa samannimiset. Dockerfile on mukana, koska uudet admin-tiedostot täytyy kopioida imageen.
2. Säilytä kaikki aiemmat ympäristömuuttujat ja /beta-data-volume. Deploy.
3. Tarkista /health: `{"ok":true,"build":"2.12.0-super-admin"}` ja /ready: `{"ok":true}`.
4. Jos SUPER_ADMIN_ACCOUNT_ID on jo oikein asetettu, kirjaudu admin-tilillä ja avaa `/super-admin` tai tilivalikon Super Admin. Muuten tee alla olevat vaiheet.

## Super Adminin aktivointi (vain oma luotettu tili)
1. Kirjaudu TALK2ME:n SaaS-versioon sillä tilillä, jonka haluat olevan ylläpitäjä. Tili voi olla erillinen Member-tyyppinen tili, joten ylläpito ei vaadi oman yhteisön perustamista.
2. Avaa samassa selaimessa osoite `https://OMA-SAAS-DOMAIN/api/me`. Kopioi vastauksen `id` (32 pientä heksamerkkiä). Älä kopioi sähköpostia, salasanaa tai yhteisötunnistetta.
3. Avaa Railway → TALK2ME SaaS -palvelu → Variables. Lisää `SUPER_ADMIN_ACCOUNT_ID` arvoksi kopioitu oman tilin tunniste. Tallenna ja deploy.
4. Avaa `https://OMA-SAAS-DOMAIN/super-admin`. Kirjaudu tarvittaessa. Vaihtoehtoisesti tilivalikossa näkyy Super Admin, kun käyttöoikeus on tunnistettu.

Tunniste ei ole salasana eikä sen tietäminen anna oikeutta. Palvelin tarkistaa kirjautuneen tilin tunnisteen joka admin-API-pyynnöllä. Älä anna muuttujaksi ulkopuolisen tiliä. Poistamalla muuttujan ja deployaamalla admin-pääsy sulkeutuu. Erillistä admin-salasanaa, rekisteröitymistä adminiksi tai julkista adminin luontitoimintoa ei ole. Käytä vahvaa yksilöllistä salasanaa; MFA ei sisälly tähän versioon.

## Hallintatoiminnot
- Overview: Creator-, Member-, yhteisö-, julkinen yhteisö-, suljettu tili- ja sponsorihakemusmäärät. MRR ja maksavat tilaukset ovat 0, koska oikea laskutus ei ole käytössä.
- Users: haku nimellä, sähköpostilla ja tilitunnisteella, sivutus, kirjautumisen sulkeminen/palauttaminen, kaikkien sessioiden mitätöinti. Oma ylläpitotili on suojattu. Kirjautumisen sulkeminen ei poista tietoja eikä pysäytä jo käynnissä olevia palvelinpuolen tapahtumia, botteja tai XP-laskentaa.
- Communities: kaikkien yhteisöjen haku ja omistajat, jäsenmäärät, julkisuuden rajoittaminen perustelulla, rajoituksen poistaminen. Julkisuuden rajoitus poistaa yhteisön Discoverista, julkiselta liittymissivulta ja julkiset kilpailut syötteestä sekä estää julkisten kilpailulinkkien avaamisen. Jäsenyydet, yksityiset kutsut ja omat jäsenille tarkoitetut toiminnot säilyvät. Rajoituksen poistamisen jälkeen Creator päättää uudelleen julkisuudesta.
- Beta & plans: Creator- ja Member-rekisteröintien erillinen avaaminen/sulkeminen. Beta-koodi tarvitaan edelleen avoimessa rekisteröinnissä. Nykyiset tilit eivät katoa. 5,99 € on suunniteltu hinta, ei veloitus.
- Sponsors: kampanjan luonti, julkaisu, sulkeminen ja hakemusten hyväksyntä/hylkäys. Vanhat sponsoritiedot säilyvät.
- Advertising: kolme varattua mainospaikkaa ja sisäiset muistiinpanot; mainoksia ei näytetä.
- Audit log: viimeisimmät 50 kaupallista/hallinnollista tapahtumaa. Sulkemisen tai rajoituksen syy säilyy aktiivisessa rajoituksessa.

## Tarkistukset
- Uuden adminin pääsy ja tavallisten käyttäjien 403 API-kutsuissa; testaa erillisellä testitilillä.
- Uuden Creatorin ja Memberin rekisteröinnin sulkeminen ja avaaminen; käytä testitilejä.
- Tarkista tavallisen Creatorin dashboard, giveaway-ikkuna, OBS-linkki ja Memberin profiili.
- Hallintapaneelin HTML/JS/CSS palvellaan omasta reitistä. JavaScript-syntaksi ja 21 kohdennettua palvelintestiä läpäistiin paikallisesti; laaja regressioajo aikakatkaistiin, selaimen päästä päähän -testiä ja Railwayn deployta ei tehty tässä paketissa.
- Tuotantoon hyväksyntä edelleen kesken: oikeat integraatiot ja OBS, SMTP, fyysiset mobiililaitteet, ensimmäinen ulkopuolinen yhteisö, tietosuoja ja käyttöehdot.

## Seuraava vaihe
Maksupalvelu ja laskutus, tilausten elinkaari, oikea MRR, maksuhäiriöt, tilien poistaminen ja tietojen vienti, ilmoitusten moderointi, mahdollinen MFA sekä mainosten/sponsorinäkyvyyden aktivointi. Vanhan Mybet-datan migraatio on poistettu roadmapilta. Tämä päivitys ei muuta tuotetta maksulliseksi.

Palautus: palauta aiempi GitHub-commit tarvittaessa. Huomaa, että aiempi koodi ei noudata tämän paketin uusia sulkemis- ja julkisuusrajoituksia; älä tee rollbackia ilman tietoista käyttöoikeuksien tarkistusta. Tarvittaessa palauta myös ennen päivitystä otettu Volume-varmuuskopio (sen jälkeen syntyneet tiedot menetetään).
