import { api, element, formatDeadline, partRow } from "/static/common.js";

const byId = (id) => document.getElementById(id);
const searchForm = byId("search");
const requestForm = byId("request");
const results = byId("results");
const message = byId("message");
const headings = {
  full: "One room for your whole stay",
  same_hotel: "Same hotel, one room move",
  nearby_hotel: "Two hotels, one move",
};
let search;
let chosen;

function reset() {
  results.replaceChildren();
  requestForm.hidden = true;
  message.textContent = "";
  message.className = "";
}

function choose(option) {
  chosen = option;
  byId("summary").replaceChildren(...option.parts.map((part, index) => partRow(part, index + 1)));
  const moves = option.parts.length > 1;
  byId("move-line").hidden = !moves;
  byId("move").required = moves;
  byId("move").checked = false;
  byId("request-error").textContent = "";
  requestForm.hidden = false;
  requestForm.scrollIntoView({ behavior: "smooth" });
}

function optionCard(option) {
  const card = element("article", "", "card");
  card.append(element("span", headings[option.kind], "tag"));
  card.append(...option.parts.map((part, index) => partRow(part, index + 1)));
  const total = element("div", "", "total");
  const button = element("button", "Choose");
  button.type = "button";
  button.addEventListener("click", () => choose(option));
  total.append(element("strong", `USD ${option.total_usd}`), button);
  card.append(total);
  return card;
}

searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  reset();
  search = {
    hotel_id: Number(byId("hotel").value),
    check_in: byId("check-in").value,
    check_out: byId("check-out").value,
    guests: Number(byId("guests").value),
  };
  try {
    const options = await api("/stays/search", search);
    message.textContent = options.length
      ? (options[0].kind === "full" ? "Good news, these rooms are free for your whole stay." : "No single room is free for every night, but you can still stay.")
      : "Nothing fits these dates. Try other dates or another hotel.";
    results.replaceChildren(...options.map(optionCard));
  } catch (error) {
    message.textContent = error.message;
    message.className = "error";
  }
});

requestForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = requestForm.querySelector("button");
  button.disabled = true;
  try {
    const request = await api("/requests", {
      search,
      parts: chosen.parts,
      guest_name: byId("name").value.trim(),
      guest_email: byId("email").value.trim(),
      accepts_move: byId("move").checked,
    });
    reset();
    requestForm.reset();
    message.textContent = `Request ${request.reference} received. This is not yet confirmed. You will get an answer by ${formatDeadline(request.reply_by)} Zanzibar time.`;
    message.className = "card";
    message.scrollIntoView({ behavior: "smooth" });
  } catch (error) {
    byId("request-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

document.querySelectorAll("[data-hotel]").forEach((button) => {
  button.addEventListener("click", () => {
    byId("hotel").value = button.dataset.hotel;
    byId("check-in").value = button.dataset.in;
    byId("check-out").value = button.dataset.out;
    byId("guests").value = 2;
    searchForm.requestSubmit();
  });
});

searchForm.addEventListener("input", reset);

const hotels = await api("/hotels");
byId("hotel").replaceChildren(...hotels.map((hotel) => new Option(hotel.name, hotel.id)));
byId("hotel").value = "201";
