export function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

export function formatDate(value) {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

export function formatDeadline(value) {
  return new Date(value).toLocaleString("en-GB", { timeZone: "Africa/Dar_es_Salaam", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function partRow(part, number) {
  const row = element("div", "", "part");
  const detail = element("div");
  detail.append(
    element("strong", `${part.room_type}, ${part.hotel}`),
    element("p", `${formatDate(part.check_in)} → ${formatDate(part.check_out)} · ${part.nights} nights · USD ${part.price_usd}`, "muted"),
  );
  row.append(element("span", String(number), "dot"), detail);
  return row;
}

export async function api(path, body) {
  const response = await fetch(`/api/v1${path}`, body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Please check the details you entered.");
  }
  return data;
}
