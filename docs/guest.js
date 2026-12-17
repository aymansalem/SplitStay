import {
  element,
  formatDeadline,
  partRow
} from "./common.js";

import {
  searchStay,
  createDemoRequest
} from "./demo.js";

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

// ==========================================
// DEMO HOTELS
// ==========================================

const hotels = [
  { id: 101, name: "Hotel 101" },
  { id: 201, name: "Hotel 201" },
];

function loadHotels() {

  const select = byId("hotel");

  select.replaceChildren(
    new Option("Select a hotel", ""),
    ...hotels.map(
      hotel => new Option(hotel.name, hotel.id)
    )
  );

  select.value = "201";
}

// ==========================================
// RESET
// ==========================================

function reset() {

  results.replaceChildren();

  requestForm.hidden = true;

  message.textContent = "";

  message.className = "";
}

// ==========================================
// SELECT A STAY
// ==========================================

let search;
let chosen;

function choose(option) {

  chosen = option;

  byId("summary").replaceChildren(
    ...option.parts.map(
      (part, index) => partRow(part, index + 1)
    )
  );

  const moves = option.parts.length > 1;

  byId("move-line").hidden = !moves;

  byId("move").required = moves;

  byId("move").checked = false;

  byId("request-error").textContent = "";

  requestForm.hidden = false;

  requestForm.scrollIntoView({
    behavior: "smooth"
  });
}

// ==========================================
// DISPLAY OPTIONS
// ==========================================

function optionCard(option) {

  const card = element("article", "", "card");

  card.append(
    element("span", headings[option.kind], "tag")
  );

  card.append(
    ...option.parts.map(
      (part, index) => partRow(part, index + 1)
    )
  );

  const total = element("div", "", "total");

  const button = element("button", "Choose");

  button.type = "button";

  button.addEventListener("click", () => {
    choose(option);
  });

  total.append(
    element("strong", `USD ${option.total_usd}`),
    button
  );

  card.append(total);

  return card;
}

// ==========================================
// SEARCH
// ==========================================

searchForm.addEventListener("submit", (event) => {

  event.preventDefault();

  reset();

  search = {
    hotel_id: Number(byId("hotel").value),

    check_in: byId("check-in").value,

    check_out: byId("check-out").value,

    guests: Number(byId("guests").value)
  };

  try {

    const options = searchStay(search);

    message.textContent =
      "Demo availability: " +
      options.length +
      " stay combinations found.";

    results.replaceChildren(
      ...options.map(optionCard)
    );

  } catch (error) {

    message.textContent = error.message;

    message.className = "error";
  }
});

// ==========================================
// DEMO BOOKING REQUEST
// ==========================================

requestForm.addEventListener("submit", (event) => {

  event.preventDefault();

  const button = requestForm.querySelector("button");

  button.disabled = true;

  try {

    if (!chosen) {
      throw new Error("Please choose a stay first.");
    }

    const request = createDemoRequest({

      search,

      parts: chosen.parts,

      guest_name: byId("name").value.trim(),

      guest_email: byId("email").value.trim(),

      accepts_move: byId("move").checked

    });

    requestForm.hidden = true;

    requestForm.reset();

    message.textContent =
      `${request.message} Reference: ${request.reference}. Total: USD ${request.total_usd}.`;

    message.className = "card";

    results.replaceChildren();

    message.scrollIntoView({
      behavior: "smooth"
    });

  } catch (error) {

    byId("request-error").textContent = error.message;

  } finally {

    button.disabled = false;
  }
});

// ==========================================
// EXAMPLE SEARCH BUTTONS
// ==========================================

document.querySelectorAll("[data-hotel]").forEach(button => {

  button.addEventListener("click", () => {

    byId("hotel").value = button.dataset.hotel;

    byId("check-in").value = button.dataset.in;

    byId("check-out").value = button.dataset.out;

    byId("guests").value = 2;

    searchForm.requestSubmit();

  });

});

// ==========================================
// RESET WHEN SEARCH CHANGES
// ==========================================

searchForm.addEventListener("input", reset);

// ==========================================
// INITIALIZE
// ==========================================

loadHotels();