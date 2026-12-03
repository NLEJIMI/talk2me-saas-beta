# TALK2ME V2.13.0 — Billing & Subscription Engine (private beta)

Pohja: V2.12.0 Super Admin. Ei vanhan Mybet-tietokannan migraatiota. Ei oikeita veloituksia tässä versiossa.

## Päivitä ensin ilman Stripeä

1. Ota SaaS-tietokannasta varmuuskopio erilliselle tallennuspaikalle. Säilytä `/beta-data`-volume ja nykyiset Railway Variables -muuttujat, mukaan lukien `SUPER_ADMIN_ACCOUNT_ID`.
2. Kopioi `PAIVITYS/`-kansion sisältö repositoryn juureen ja korvaa samannimiset tiedostot. Mukana on päivitetty Dockerfile, joka kopioi uuden `billing.py`-moduulin.
3. Deploy. `/health` vastaa `{"ok":true,"build":"2.13.0-billing"}` ja `/ready` vastaa `{"ok":true}`.
4. Billing on oletuksena `off`. Kaikki nykyiset ja uudet Creatorit saavat maksuttoman beta-käyttöoikeuden, Member on maksuton. Yhden oman yhteisön rajoitus säilyy.
5. Avaa `/super-admin` → Billing. Käytä ensin vain testitiliä, kun kokeilet beta-oikeuden poistamista ja palauttamista. Creator Plan löytyy Creatorin tilivalikosta.

## Stripe sandbox (valinnainen, ei live-maksuja)

Käytä Stripe Dashboardin erillistä sandboxia. Tee siellä TALK2ME Creator -tuote, jonka aktiivinen recurring Price on EUR 5,99/kk, yksi kuukausi ja kiinteä yksikköhinta. Ei trialia, alennuksia, hinnoittelun vaihtoa, usage-based hinnoittelua tai useita kappaleita tässä testiversiossa. Configure Customer Portal: salli maksutavan päivitys, laskuhistoria ja tilauksen peruutus kauden lopussa. Älä salli tuotteen vaihto- tai määränmuutoksia.

Luo sandboxiin webhook endpoint `https://OMA-DOMAIN/hooks/stripe` (snapshot events). Valitse seuraavat tapahtumat:

- checkout.session.completed, checkout.session.expired
- customer.subscription.created, customer.subscription.updated, customer.subscription.deleted
- customer.subscription.paused, customer.subscription.resumed
- invoice.paid, invoice.payment_failed, invoice.payment_action_required

Railway Variables:

| Nimi | Arvo |
|---|---|
| `BILLING_MODE` | `test` (oletus `off`) |
| `STRIPE_SECRET_KEY` | sandboxin `sk_test_...` |
| `STRIPE_PRICE_ID` | sandboxin kuukausihinnan `price_...` |
| `STRIPE_WEBHOOK_SECRET` | kyseisen sandbox endpointin `whsec_...` |

Älä kirjoita salaisuuksia GitHubiin, chattiin tai selaimen frontendiin. Aseta muuttujat ennen deployta. Live-avaimet ja `BILLING_MODE=live` hylätään tarkoituksella. API-pyynnöille on määritetty Stripe API -versio 2024-06-20; webhookin payloadista käytetään vain tapahtuman tunnistetta, tyyppiä, testitilaa ja asiakastunnistetta, tilaus haetaan uudelleen palvelinrajapinnasta.

## Hyväksyntätesti sandboxissa

- Creator Plan → Start test subscription. Käytä vain Stripen testikorttia (esim. 4242 4242 4242 4242, tuleva päättymiskuukausi, test-CVC).
- Palaa TALK2ME:hen. Tarkista test subscription status sekä `/super-admin` → Billing. Test MRR 5,99 € aktiivista hyväksyttyä testitilausta kohti; Actual MRR 0,00 €.
- Manage test billing → peruuta tilaus kauden lopussa. Tarkista cancel-at-end -tila. Testaa myös maksutavan vaihto, laskuhistoria, uusiminen ja epäonnistunut maksu Stripen sandbox-työkaluilla ja varmista webhookit Dashboardista.
- Kokeile yhden testikäyttäjän beta access -oikeuden poistamista. Jos tilaus ei ole aktiivinen ja maksettu, Creatorin yhteisön muokkauspyynnöt estetään. Lukuoikeudet, tiliasetukset ja tilauksen hallinta jäävät. Palauta beta-oikeus administa testin jälkeen.
- Testaa Memberin normaali maksuton käyttö, yhteisön viestiseuranta, OBS ja raffle. Taustalla toimivat integraatiot ja jäsenen toiminta eivät pysähdy beta-oikeuden poistamiseen; tietoja ei poisteta.

## Toimintalogiikka ja rajaukset

Tilausstatus tulee Stripen palvelinrajapinnasta, ei success-URL:sta. Webhookin alkuperä tarkistetaan raakaviestistä HMAC-SHA256:lla, 5 minuutin aikaikkunalla ja testitilan tarkistuksella. Tapahtumat deduplikoidaan tietokantaan. Olemassa oleva avoin Checkout ja asiakastunniste käytetään uudelleen. Uuden session luonti käyttää idempotenssiavainta. Taustatarkistus käsittelee enintään kymmenen vanhentunutta tilausstatusta minuutin välein ja pyrkii päivittämään ne viiden minuutin ikäisinä; isoissa määrissä viive kasvaa. Tämä on suunniteltu nykyiseen yhden palvelinprosessin SQLite-ympäristöön.

Tilaus antaa testikäyttöoikeuden, kun status on active, viimeisin lasku paid, kausi ei ole päättynyt, hinta vastaa määritettyä 5,99 euron kuukausihintaa eikä asiakkaalla ole ristiriitaisia tilauksia. Past_due, unpaid, canceled, incomplete, paused ja tarkistusta vaativa tila eivät anna testikäyttöoikeutta. Maksuttoman betan oikeus on erillinen. MRR on listahintaan perustuva testimittari eikä tilitetty tulo, veroton liikevaihto tai kirjanpitoraportti. Oikeaa MRR:ää ei kerry tässä versiossa.

Stripe-sandboxin verkkopyyntöjä tai oikeaa Customer Portal -kokemusta ei ole testattu tässä ympäristössä. Testit käyttävät simuloituja Stripe-vastauksia. Oikean Stripe-tilin soveltuvuus palvelun toimialaan (mukaan lukien iGaming-yhteisöt), verot, palautukset, peruutusehdot, tietosuoja ja maksupalvelun hyväksyntä on selvitettävä ennen oikeita veloituksia. Tämä versio ei ole kaupallisen lanseerauksen valmis laskutusjärjestelmä. Käyttöehdot, moderointi ja tilin poistaminen tulevat erillisessä paketissa.

Jos ilmenee ongelma: vaihda BILLING_MODE=off. Tämä estää testilaskutuksen, mutta ei automaattisesti muuta adminin jo poistamia beta-oikeuksia. Palauta ne Super Administa tarpeen mukaan. Stripeen luodut testitilaukset voi peruuttaa Stripe Dashboardista. Tietokannan varmuuskopiosta palauttaminen tarvittaessa pysäytetyllä palvelulla aiempien ohjeiden mukaisesti; palautus voi hävittää varmuuskopion jälkeiset tapahtumat.

## Viralliset dokumentaatiot

- https://docs.stripe.com/billing/subscriptions/build-subscriptions
- https://docs.stripe.com/webhooks/signature
- https://docs.stripe.com/customer-management/integrate-customer-portal
