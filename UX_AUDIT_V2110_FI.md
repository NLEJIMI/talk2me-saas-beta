# V2.11.0 — Toimintojen jäsentely ja löydetyt päällekkäisyydet

Tarkastettu V2.10.0:n Creator/Member-käyttöliittymä, live_tools.py, aiempien versioiden studio.py sekä vanhan V1.9.x Giveaway Studion rakenne. Tämä on rajattu lähdekoodin ja toimintovirtojen auditointi, ei täydellinen ulkoisten rajapintojen tietoturva-auditointi.

| Havainto | Ratkaisu |
| --- | --- |
| Connections oli Communityn välilehti, vaikka alustayhteydet ovat järjestelmän kriittinen perusta. | Oma päävalikko ja kolme selkeää välilehteä: Platforms, Message tracking, My linked accounts. |
| Activity & XP sisälsi kanavien teknistä seuranta-asetusta ja henkilökohtaisia tilikytkentöjä. | Siirretty Connectionsiin. XP-asetukset ja tilastot jäävät Engagementiin. |
| Kanavakortin Enable tracking ja XP-sivun Enable tracking olivat sama toiminto kahdessa paikassa. | Kanavakortti ohjaa Message tracking -välilehdelle. |
| Branding sisälsi visuaaliset asetukset, Discover-asetukset ja koko kutsuanalytiikan. | Growth & invitations erillisenä välilehtenä. Members näyttää jäsenet, yksityinen kertakäyttökutsu on Growthissa. |
| Missions oli Engagementissa, vaikka widget-kortteja käytettiin tehtävien aktivointiin. | Mission content Widget Libraryn rinnalle, kortin asetusnäkymä ohjaa esivalittuun tehtävätyyppiin. |
| Widgetin ON/OFF löytyi sekä kortista että asetuslomakkeesta. | Kortin kytkin on aktivoinnin hallintapaikka. Asetusten tallennus ei muuta aktivoitua tilaa. |
| 3 arvontaanimaatiota olivat erillisiä työkaluja, osallistujalistoja ja lähteitä. Lisäksi legacy manual draw oli erillinen arvonta. | Yksi Giveaway Studio, yksi per yhteisö tallennettu OBS-tunniste, yhteinen lista ja historia, erillinen raffle-ikkuna. Valinta tehdään animaatiovalikosta. |
| Creatorin Overview-laskuri katsoi vain vanhoja manuaalisia arvontoja. | Nyt yhteisen arvontahistorian määrä. |
| Creatorin sivujen koristeellinen yhteisöhero ja eritasoinen navigaatio kuluttivat tilaa. | Tiiviimpi Creator-työpöytä, johdonmukaiset pääkohdat ja vaakavälilehdet. Memberin yhteisön brändi ja yläpalkki säilytetty. |
| Aikaisempi healthcheck ei tarkistanut tietokantaa. | /ready lukutesti ja minuutin request/5xx/429-lokiseuranta. |
| SQLite-tiedoston kopiointi käynnissä olevasta WAL-tietokannasta voi olla epäjohdonmukainen. | SQLite Online Backup API, eheystarkistus, atominen tiedostonvaihto ja palautustesti. |

## Ei muutettu

Creatorin perustilaus sisältää edelleen yhden yhteisön. Memberin Join a community säilyy yläpalkissa. Widgetien aktivoitu XP-pelilogiikka on yhteisökohtainen, eikä omaa valuuttaa lisätty. Vanhat giveaway-animaatiot/grafiikat pysyvät; Slots käyttää nykyistä nimirullan animaatiota. Sponsorointi, XP, kilpailut ja muiden widgetien OBS-tunnisteet säilyvät. Oikeiden ulkoisten järjestelmien hyväksyntätestit ovat vielä edessä.
