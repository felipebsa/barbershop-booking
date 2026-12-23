// Recebe os avisos de reserva nova mesmo com o painel fechado.
addEventListener("push", (event) => {
  const { title, body } = event.data.json();
  event.waitUntil(
    registration.showNotification(title, { body, icon: "/icone-192.png", badge: "/icone-192.png", lang: "pt-BR" }),
  );
});

addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const panel = windows.find((w) => new URL(w.url).pathname.startsWith("/painel"));
      return panel ? panel.focus() : clients.openWindow("/painel/");
    }),
  );
});
