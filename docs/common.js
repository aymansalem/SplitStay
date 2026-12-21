// SplitStay API configuration

export const API_BASE_URL = "https://splitstay-production.up.railway.app";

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
      `${formatDate(part.check_in)} â†’ ${formatDate(part.check_out)} Â· ${part.nights} nights Â· USD ${part.price_usd}`,
      "muted",
    ),
  );

  row.append(element("span", String(number), "dot"), detail);

  return row;
}

// API communication
export async function api(path, body) {
  const options = {
    method: body !== undefined ? "POST" : "GET",
    headers: {
      "ngrok-skip-browser-warning": "true",
    },
  };

  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let response;

  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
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
        : "The server could not complete your request.",
    );
  }

  return data;
}
