# TALK2ME V2.2.1 – OAuth Callback Fix

Pohja: V2.2.0 Activity & XP Engine. Asenna vain SaaS-repositoryyn, ei Mybetin tuotantoon. Varmuuskopioi SaaS-volume. Pura ZIP ja korvaa PAIVITYS-kansion tiedostot repositoryn juuressa. Tietokannan skeemaa, olemassa olevia yhteyksiä, webhookeja, XP-sääntöjä tai salausavainta ei muuteta. Asenna ensin V2.2.0, jos sitä ei vielä ole.

## Railway
- PORT=8000
- PUBLIC_ORIGIN=https://talk2me-saas-beta-production.up.railway.app (ei polkua eikä lainausmerkkejä)
- Pidä nykyiset Client ID / Client Secret -arvot ja STUDIO_ENCRYPTION_KEY ennallaan, ellei käytössä ole väärä Developer App.
- /health: {"ok":true,"build":"2.2.1-oauth"}

## Developer App -asetukset
Lisää/kirjaa täsmälleen seuraavat Redirect URL -osoitteet niihin sovelluksiin, joiden Client ID on Railwayssa:
- Kick: https://talk2me-saas-beta-production.up.railway.app/oauth/kick/callback
- Discord: https://talk2me-saas-beta-production.up.railway.app/oauth/discord/callback
- Twitch: https://talk2me-saas-beta-production.up.railway.app/oauth/twitch/callback
Älä muuta Mybetin nykyisen Developer Appin webhookia tai poista sen redirectiä. Jos Kick sallii vain yhden redirectin ja vanha on käytössä, käytä erillistä SaaS-appia. Creator Studio / Connections näyttää palvelimen todelliset redirectit.

## Testaus selaimessa
Kirjaudu SaaS-osoitteeseen samassa tavallisessa selainikkunassa, jossa aloitat Connect-toiminnon. Päivitä Ctrl+F5. Aloita uusi valtuutus, älä avaa callback-osoitetta käsin. Jos palaamisen ensimmäinen pyyntö ei sisällä voimassa olevaa istuntoevästettä, sivu näyttää Continue authorization -painikkeen. Paina sitä samassa selaimessa. Jos alkuperäinen istunto ei enää ole käytettävissä, palaa etusivulle, kirjaudu ja aloita Connect uudelleen. Korjaus ei ohita session/state/PKCE-tarkistuksia tai luo kirjautumista OAuth-paluusta.
Discordissa valitse valtuutuksen jälkeen palvelin ja tallenna. Telegram-yhteyteen ei tehdä muutoksia.

## Rajoitukset
19 paikallista Python HTTP- ja regressiotestiä läpäisty. JavaScriptin syntaksi tarkistettu. Palveluntarjoajien vastaukset simuloitu; todellista Kick/Twitch/Discord-valtuutusta tai Railway-deploymentia ei testattu. Puuttuvan evästeen syytä ei voida vahvistaa kuvakaappauksesta. Discordin redirect-virhe vaatii oikeat Developer App -asetukset eikä katoa pelkällä koodipäivityksellä.
