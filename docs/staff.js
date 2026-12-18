import { api, element, partRow } from "./common.js";

const list = document.getElementById("requests");
const message = document.getElementById("message");

async function decide(reference, decision) {
  message.textContent = "";

  try {
    await api(
      `/requests/${encodeURIComponent(reference)}/decision`,
      { decision }
    );

    message.textContent =
      `Request ${reference} ${decision === "accept" ? "accepted" : "declined"}.`;

    message.className = "card";

  } catch (error) {
    message.textContent = error.message;
    message.className = "error";
  }

  await refresh();
}

function requestCard(request) {
  const card = element("article", "", "card");

  card.append(
    element("span", request.status.toUpperCase(), "tag"),
    element("h2", `${request.reference} · ${request.guest_name}`),
    element(
      "p",
      `${request.guest_email} · ${request.guests} guest(s)`,
      "muted"
    ),
    element(
      "p",
      `${request.check_in} → ${request.check_out}`,
      "muted"
    ),
    ...request.parts.map((part, index) =>
      partRow(part, index + 1)
    ),
    element("strong", `Total USD ${request.estimated_total}`)
  );

  if (request.status === "PENDING") {
    const actions = element("div", "", "actions");

    const accept = element("button", "Accept");
    accept.type = "button";

    accept.addEventListener("click", () =>
      decide(request.reference, "accept")
    );

    const decline = element("button", "Decline", "secondary");
    decline.type = "button";

    decline.addEventListener("click", () =>
      decide(request.reference, "decline")
    );

    actions.append(accept, decline);
    card.append(actions);
  }

  return card;
}

async function refresh() {
  try {
    const requests = await api("/requests");

    list.replaceChildren(
      ...(requests.length
        ? requests.map(requestCard)
        : [element("p", "No requests yet.", "muted")]
      )
    );

  } catch (error) {
    message.textContent = error.message;
    message.className = "error";
  }
}

await refresh();

setInterval(refresh, 10000);