# TALK2ME 2.0.0 – SaaS Foundation / private beta

**Älä kopioi tämän paketin tiedostoja Mybetin nykyiseen GitHub-projektin juureen.** Tämä on itsenäinen uusi palvelu eikä tuotantopäivitys. Nykyinen Mybet jää toimintaan V1.9.8-versiossa (käyttäjän ilmoittaman version mukaan).

## Mitä on valmiina
- SQLite-pohjainen monen yhteisön rekisteri: accounts, communities, memberships, community_settings, invites, sessions, audit.
- Creator voi luoda useita yhteisöjä. Member voi liittyä kutsulla. Creator voi liittyä toiseen yhteisöön Member-roolissa. Yhteisössä on tässä vaiheessa yksi owner; omistajuuden siirtoa tai lisäadminrooleja ei ole toteutettu.
- Jokainen suojattu API tarkistaa palvelimella jäsenyyden ja tarvittaessa owner-oikeuden. Yhteisö-ID ei itsessään anna oikeuksia. Asetukset ja jäsenet rajataan yhteisön ID:llä.
- Kutsukoodi kertakäyttöinen, voimassa 24 h. Tunnukset, istunnot ja kutsut tallennetaan suojatusti: PBKDF2-SHA256 600 000 kierrosta + satunnainen suola, istuntojen ja kutsujen SHA-256-tiivisteet, HttpOnly/SameSite/Secure-istuntoeväste HTTPS-tuotannossa. POST-pyynnöissä tarkistetaan Origin.
- Selainkäyttöliittymä: rekisteröityminen, kirjautuminen, yhteisön luonti, liittyminen, asetukset, kutsut, jäsenen poistaminen ja yhteisön vaihtaminen.

## 1. Varmuuskopioi nykyinen tuotanto ennen betan käyttöönottoa
1. GitHubissa tarkista Railwayn viimeisen onnistuneen deploymentin commit SHA ja ota siitä tagi (esim. `mybet-v1.9.8-stable`) tai lataa kyseisen commitin lähdekoodi. Paketin kanssa toimitettu erillinen lähdekoodiarkisto on rekonstruoitu aikaisemmista ZIP-tiedostoista; sitä ei ole verrattu live-commitiin.
2. Railway: valitse nykyinen Mybet-palvelu ja sen nykyinen Volume > Backups > luo manuaalinen varmuuskopio. Älä käytä Restore/Wipe/Delete-toimintoja. Tarkista että backup näkyy valmiina. https://docs.railway.com/volumes/backups
3. Tee lisäksi SQLite:n online-varmuuskopio nykyisen palvelun shellissä, jos pääset sinne Railway CLI:n SSH:lla (varmista oikea palvelu ja ympäristö). Nykyisen lähdekoodin Dockerfile sisältää `/app/backup_database.py`; suorita `python /app/backup_database.py` nykyisessä palvelussa. Se käyttää SQLite backup APIa ja tarkistaa eheyden. Varmista lokista `TALK2ME BACKUP: completed` ja polku. Älä kopioi pelkkää live-.db-tiedostoa WAL-käytön aikana. Lataa valmis snapshot turvalliseen yksityiseen säilytykseen Railwayn volume-tiedostotoiminnoilla. https://docs.railway.com/cli/ssh
4. Tallenna nykyiset Railway-asetukset ja salaisuudet yksityiseen salaisuushallintaan (ei GitHubiin, ei tähän beta-pakettiin). Älä siirrä nykyisiä token-arvoja betaan.
5. Merkitse backup suoritetuksi vasta kun se on todella tehty. Älä testaa palautusta Mybetin live-palvelussa.

## 2. Paikallinen kokeilu (ei tuotantotietoja)
Python 3.11+ riittää; ei ulkoisia Python-riippuvuuksia. Avaa kansio terminaalissa.
PowerShell:
```
$env:LOCAL_DEV='1'
$env:PUBLIC_ORIGIN='http://127.0.0.1:8000'
$env:BETA_SIGNUP_CODE='vaihda-tahan-satunnainen-pitka-koodi'
python server.py
```
Avaa http://127.0.0.1:8000. Paikallinen tietokanta tallennetaan local-data-kansioon. Älä käytä tätä koodiesimerkkiä julkisessa betassa. Luo vahva koodi esim. `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## 3. Railway – erillinen palvelu
1. Luo **uusi yksityinen GitHub-repository** esim. `talk2me-saas-beta` ja lisää tämän beta-kansion sisältö sen juureen.
2. Luo **uusi Railway-projekti** ja palvelu GitHub-repositorysta. Älä kopioi Mybetin ympäristömuuttujia, älä liitä olemassa olevaa Mybet-volumea. Yksi replica.
3. Liitä uusi tyhjä Volume mount pathilla `/beta-data`. Ohjelma kieltäytyy käynnistymästä ilman liitettyä volumea (tarkistaa mountin). Älä aseta DATABASE_PATH:ia.
4. Luo palvelulle Railway HTTPS-domain. Aseta Variables: `PUBLIC_ORIGIN=https://<uuden-palvelun-domain>` (ei polkua), `BETA_SIGNUP_CODE=<satunnainen vähintään 20-merkkinen salaisuus>`. Älä aseta LOCAL_DEV:tä. PORT määräytyy Railwayssa. Healthcheck `/health`.
5. Deploy. Kirjaudu uudella beta-tunnuksella, luo kaksi testiyhteisöä ja testaa jäsenkutsu. Pidä beta-koodi vain kutsutuilla testaajilla. Yhteisökutsun lisäksi uuden käyttäjän rekisteröityminen edellyttää beta-koodia.

## 4. Seuraava vaihe – nykyisten moottorien siirto
Tässä paketissa EI ole liitetty nykyisiä XP-, Kick-, Discord-, Telegram-, Giveaway-, OBS- tai Chat Games -moottoreita. Myöskään tilausta, laskutusta, sähköpostivahvistusta, salasanan palautusta, MFA:ta, julkista yhteisöhakua, yksityisyys-/poistopyyntöjen hallintaa tai täyttä tietoturva-auditointia ei ole toteutettu. Tämä on rajattu kutsutesti, ei valmis julkinen SaaS.
Nykyinen legacy-backend käyttää yhden yhteisön globaaleja Store-olioita ja tauluja. Jokainen legacy-reitti, botin event-käsittely, ajastin, XP-kirjaus, OBS-avain ja integraatiotunnus on eristettävä ennen siirtoa. Yhteinen alustatietokanta tarjoaa membership-rajan; seuraavassa vaiheessa yhteisökohtaisille moottoreille voidaan toteuttaa omat datastoret. Käyttäjä-ID:n tai tenant-ID:n hyväksyminen selaimelta ilman palvelinpuolen valtuutusta on kielletty. Mybetin tietoja ei ole siirretty.

## Testit
`python -m unittest -v test_foundation` (käynnistää paikallisen HTTP-palvelimen). Testaa Creator A/B, Member, ristikkäiset käyttöoikeudet, kutsun kertakäyttöisyys, jäsenen poistaminen, istunnon mitätöinti ja tietojen säilyminen. `node --check ui.js` jos Node on käytettävissä. Ei live-Railwayta eikä ulkoisia API-kutsuja. Rate limiting on yksiprosessinen; proxy-ympäristössä jaettu IP voi rajoittaa useita käyttäjiä. Ennen julkista avaamista tarvitaan parempi auth rate limiting, email verification, password reset, auditointi ja jatkuva tietoturvavalvonta.
