# Twilio Verify phone verification

Production referral submission uses Twilio Verify to confirm control of an
Indian mobile number. Verify is separate from the optional Twilio Programmable
Voice integration.

## Set up the Verify service

1. In the Twilio Console, create a **Verify Service** and enable **SMS** as a
   verification channel.
2. Copy the service SID (starts with `VA`) into
   `TWILIO_VERIFY_SERVICE_SID`.
3. Copy the Account SID (starts with `AC`) and Account Auth Token from the
   Twilio Console into `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`.
4. Configure the Verify service's allowed destinations and SMS settings for
   India. Complete any sender, carrier, or regulatory requirements shown in
   Twilio, then verify delivery to the mobile networks used by the pilot.
5. Keep these server-only credentials in the deployment secret manager or
   untracked `.env`. Never put the Auth Token in a `VITE_*` setting, source
   control, screenshots, or chat messages.

`TWILIO_PHONE_NUMBER` is not used by Verify SMS. It is only for the optional
Programmable Voice feature. Do not buy or configure a phone number just to use
Verify.

## Optional inbound voice calling

The phone-call path uses the separately packaged Pipecat/Whisper/Piper
telephony dependencies and is disabled by default. To enable it on a Docker
host, set `INSTALL_TELEPHONY=true`, `ENABLE_TELEPHONY=true`, and
`TWILIO_PHONE_NUMBER` in the untracked `.env`. Configure the Twilio number's
**A call comes in** webhook as `https://YOUR_DOMAIN/twilio/voice` with HTTP
POST. The HTTPS and WebSocket public URLs are set by the production Compose
overlay; the latter points at `/twilio/media`. Rebuild and restart with the
production Compose files after changing these settings. Startup fails clearly
if voice is enabled without its required credentials, public endpoints,
number, or telephony Python dependencies.

The bundled Whisper default is English-only. Validate the selected STT/TTS
models, latency, call quality, privacy, and Indian-language performance before
offering phone calls to families; browser speech support is a separate path.

## Application behavior

The family first gives consent to store information and to be contacted. The
backend sends the number to Verify, rate-limits code requests and attempts, and
records successful verification on that intake session. Referral submission
then separately requires the family to select a provider and confirm
provider-specific information-sharing consent. A successful referral enters
the Zenkai staff queue; it is not automatically sent to a provider.

Phone verification proves access to that number only. It does not verify a
person's identity, authority to act for the care recipient, or a provider's
licensing. Twilio Verify is an external processor for the phone number and
verification transaction; Zenkai does not send the care history to Twilio.
Review SMS pricing, destination rules, local regulations, and the intended
privacy notice before enabling this in production.

For the full local-server deployment requirements, see
[pilot-deployment.md](pilot-deployment.md).
