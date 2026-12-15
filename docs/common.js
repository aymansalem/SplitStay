// SplitStay API configuration
// Add your Render backend URL here after the backend is deployed.
const API_BASE_URL = "";

export function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

export function formatDate(value) {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function formatDeadline(value) {
  return new Date(value).toLocaleString("en-GB", {
    timeZone: "Africa/Dar_es_Salaam",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function partRow(part, number) {
  const row = element("div", "", "part");
  const detail = element("div");

  detail.append(
    element("strong", `${part.room_type}, ${part.hotel}`),
    element(
      "p",
      `${formatDate(part.check_in)} → ${formatDate(part.check_out)} · ${part.nights} nights · USD ${part.price_usd}`,
      "muted",
    ),
  );

  row.append(element("span", String(number), "dot"), detail);

  return row;
}

export async function api(path, body) {
  if (!API_BASE_URL) {
    throw new Error(
      "SplitStay booking server is not connected yet. Please try again later.",
    );
  }

  const options = body
    ? {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      }
    : {
        method: "GET",
      };

  let response;

  try {
    response = await fetch(`${API_BASE_URL}/api/v1${path}`, options);
  } catch {
    throw new Error(
      "Unable to connect to the SplitStay booking server. Please try again.",
    );
  }

  let data;

  try {
    data = await response.json();
  } catch {
    throw new Error("The booking server returned an invalid response.");
  }

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Please check the details you entered.",
    );
  }

  return data;
}