---
title: User guide
nav_order: 10
---

# Jellyfin and Seerr: user guide

Use **Seerr** to find and request movies and shows. Use **Jellyfin** to watch them.

Your administrator will provide the links and login details for both services:

- **Seerr:** <a data-domain-service="requests"><code>https://requests.&lt;DOMAIN&gt;</code></a>
- **Jellyfin:** <a data-domain-service="watch"><code>https://watch.&lt;DOMAIN&gt;</code></a>

The service-name links <a data-domain-service="seerr"><code>https://seerr.&lt;DOMAIN&gt;</code></a> and
<a data-domain-service="jellyfin"><code>https://jellyfin.&lt;DOMAIN&gt;</code></a> also work.

<blockquote data-domain-admin-note>
<p><strong>For administrators:</strong> Before sharing this guide, append
<code>?domain=example.com</code> to its URL, replacing <code>example.com</code> with your base domain
(without <code>https://</code>). The service links above will then be filled in and clickable.</p>
</blockquote>

You can use either service in a web browser, or install a compatible app on your device.

Your administrator may provide an initial password. Keep it unless they ask you to change it. If you
do change it, use a strong, unique password of at least 14 characters. A passphrase made from four
or more unrelated words is a good option. Do not reuse a password from another service.

## Is it safe to use?

Jellyfin and Seerr use HTTPS encryption. This protects your sign-in details and video stream while
they travel between your device and the server, so your ISP or someone monitoring the network cannot
read the content. Your administrator manages the service and may be able to see your requests and
viewing activity.

No downloading happens on your device. Your administrator's server fetches the content from their
Usenet provider over an encrypted connection, then it is transmitted to you over the encrypted
HTTPS connection.

## Request something to watch

1. Open Seerr and search for a movie or show.
2. Open the title and choose **Request**.
3. For a show, choose whether to request the whole show or specific seasons.
4. Check the request status from your requests list.

When requesting anime, choose the **Direct Play (Anime)** quality profile.

Requests can take a few minutes to become available. Once a request is ready, it will appear in
Jellyfin. If a title is already available, Seerr will show that instead of asking you to request
it again.

## Watch something

1. Open Jellyfin and choose a library, or search for a title.
2. Select the title and choose **Play**.
3. Use the player controls to pause, seek, change the volume, or select an audio track or subtitle.

Jellyfin remembers your progress, so you can continue watching later. You can also add titles to
your favorites and mark them watched or unwatched.

## Recommended apps

The web app works on most devices, but a dedicated app usually provides a better experience. The
library uses filesystem symlinks, so standard Jellyfin clients can browse and download media. A
client download fetches the full file through InfiniDysk and counts against your Usenet transfer
allowance.

Recommended clients:

- **Apple devices, if you're happy to use a paid app:** [JellySee](https://apps.apple.com/us/app/jellysee/id6748783768).
- **Other devices, or if you want a free app:** [Moonfin](https://moonfin.io/), a free client available
  across many platforms. Moonfin is also an option on Apple devices.

Both JellySee and Moonfin can connect to Seerr, so you can browse and request titles in either app.
Use the Seerr address and account provided by your administrator. You can also use Seerr in a web
browser.

If neither fits your device, try an official Jellyfin app, Samsung's Tizen app, or Kodi with the
Jellyfin add-on. Availability varies by device and app store; see the
[Jellyfin clients page](https://jellyfin.org/downloads/clients/) for more options. When an app asks
for the server address, use the Jellyfin link provided by your administrator.

## If something does not work

- If new content is not visible, refresh the page or close and reopen the app.
- If playback fails, try a different audio track or temporarily turn subtitles off.
- If playback buffers, try using a wired or stronger Wi-Fi connection.
- If a request has not become available after a reasonable wait, contact your administrator.

When reporting a problem, include the title, the device and app you are using, and any error message
shown on screen.

<script>
  (() => {
    const params = new URLSearchParams(window.location.search);
    const domain = params.get("domain");
    const validDomain =
      /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))*$/i;

    if (params.has("domain")) {
      document.querySelector("[data-domain-admin-note]").hidden = true;
    }

    if (!domain || !validDomain.test(domain)) return;

    document.querySelectorAll("[data-domain-service]").forEach((link) => {
      const url = `https://${link.dataset.domainService}.${domain}`;
      link.href = url;
      link.querySelector("code").textContent = url;
    });
  })();
</script>
