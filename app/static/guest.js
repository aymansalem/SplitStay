import { element, partRow, api } from "./common.js";
import { searchStay, createDemoRequest } from "./demo.js";

const byId = (id) => document.getElementById(id);

const searchForm = byId("search");
const requestForm = byId("request");
const results = byId("results");
const message = byId("message");

let hotels = [];
let roomTypesByHotel = {};
let search = null;
let chosen = null;

const headings = {
  full: "One room for your whole stay",
  same_hotel: "Same hotel, one room move",
  nearby_hotel: "Two hotels, one move",
};

const ROOM_IMAGES = {
  "Standard Room": "./images/rooms/standard-room.jpg",
  "Double Room": "./images/rooms/double-room.jpg",
  "Deluxe Room": "./images/rooms/deluxe-room.jpg",
  "Sea View Room": "./images/rooms/sea-view-room.jpg",
};

// ==========================================
// LOAD HOTELS
// ==========================================

async function loadHotels() {
  const select = byId("hotel");

  select.disabled = true;
  select.replaceChildren(
    new Option("Loading hotels...", "")
  );

  try {
    const data = await api("/hotels");

    if (!Array.isArray(data.hotels) || data.hotels.length === 0) {
      throw new Error("No hotels are currently available.");
    }

    hotels = data.hotels;

    select.replaceChildren(
      new Option("Select a hotel", ""),
      ...hotels.map(
        (hotel) => new Option(hotel.name, hotel.id)
      )
    );

    select.value = hotels.some(
      (hotel) => Number(hotel.id) === 201
    )
      ? "201"
      : String(hotels[0].id);

    select.disabled = false;

    message.textContent = "";
    message.className = "";

    await loadRoomTypes(select.value);

  } catch (error) {
    select.replaceChildren(
      new Option("Hotels unavailable", "")
    );

    message.textContent =
      `Could not load hotels: ${error.message}`;

    message.className = "error";
  }
}

// ==========================================
// LOAD ROOM TYPES
// ==========================================

async function loadRoomTypes(hotelId) {
  if (!hotelId) return;

  if (roomTypesByHotel[hotelId]) return;

  try {
    const data = await api(
      `/room-types?hotel_id=${encodeURIComponent(hotelId)}`
    );

    if (
      !Array.isArray(data.room_types) ||
      data.room_types.length === 0
    ) {
      throw new Error("No room types are available.");
    }

    roomTypesByHotel[hotelId] = data.room_types;

  } catch (error) {
    throw new Error(
      `Could not load room types: ${error.message}`
    );
  }
}

// ==========================================
// RESET
// ==========================================

function reset() {
  results.replaceChildren();
  requestForm.hidden = true;
  message.textContent = "";
  message.className = "";
  chosen = null;
}

// ==========================================
// ROOM PHOTOGRAPHS
// ==========================================

function roomImage(part) {
  const wrapper = element("div", "", "room-image-wrap");
  const image = document.createElement("img");

  image.className = "room-image";

  image.src = ROOM_IMAGES[part.room_type] ||
    "./images/rooms/room-placeholder.jpg";

  image.alt = `${part.room_type} at ${part.hotel}`;
  image.loading = "lazy";

  image.onerror = () => {
    image.remove();
    wrapper.classList.add("image-not-added");
    wrapper.textContent =
      `Add photograph: ${part.room_type}`;
  };

  wrapper.append(image);

  return wrapper;
}

// ==========================================
// CHOOSE OPTION
// ==========================================

function choose(option) {
  chosen = option;

  byId("summary").replaceChildren(
    ...option.parts.map((part, index) =>
      partRow(part, index + 1)
    )
  );

  const moves = option.parts.length > 1;

  byId("move-line").hidden = !moves;
  byId("move").required = moves;
  byId("move").checked = false;

  byId("request-error").textContent = "";

  requestForm.hidden = false;
  requestForm.scrollIntoView({ behavior: "smooth" });
}

// ==========================================
// OPTION CARD
// ==========================================

function optionCard(option) {
  const card = element("article", "", "card");

  card.append(
    element("span", headings[option.kind], "tag")
  );

  option.parts.forEach((part, index) => {
    card.append(roomImage(part));
    card.append(partRow(part, index + 1));
  });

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
// HOTEL SELECTION
// ==========================================

byId("hotel").addEventListener("change", async () => {
  reset();

  const hotelId = byId("hotel").value;

  if (!hotelId) return;

  try {
    await loadRoomTypes(hotelId);
    message.textContent = "";

  } catch (error) {
    message.textContent = error.message;
    message.className = "error";
  }
});

// ==========================================
// SEARCH
// Availability remains simulated.
// Room types come from Supabase.
// ==========================================

searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  reset();

  const hotelId = byId("hotel").value;

  if (!hotelId) {
    message.textContent = "Please select a hotel.";
    message.className = "error";
    return;
  }

  search = {
    hotel_id: Number(hotelId),
    check_in: byId("check-in").value,
    check_out: byId("check-out").value,
    guests: Number(byId("guests").value),
  };

  try {
    // Load selected hotel's room types.
    await loadRoomTypes(hotelId);

    // Load the alternative hotel's room types.
    const alternativeHotel = hotels.find(
      (hotel) => Number(hotel.id) !== Number(hotelId)
    );

    if (alternativeHotel) {
      await loadRoomTypes(alternativeHotel.id);
    }

    // Generate simulated availability using live room names.
    const options = searchStay(
      search,
      hotels,
      roomTypesByHotel
    );

    message.textContent =
      "Demo availability results. These are simulated, not live hotel inventory.";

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
      throw new Error("Please select a stay first.");
    }

    const request = createDemoRequest({
      search,
      parts: chosen.parts,
      guest_name: byId("name").value.trim(),
      guest_email: byId("email").value.trim(),
      accepts_move: byId("move").checked,
    });

    reset();
    requestForm.reset();

    message.textContent =
      `${request.message} Reference: ${request.reference}. ` +
      `Estimated total: USD ${request.total_usd}.`;

    message.className = "card";
    message.scrollIntoView({ behavior: "smooth" });

  } catch (error) {
    byId("request-error").textContent = error.message;

  } finally {
    button.disabled = false;
  }
});

// ==========================================
// EXAMPLE SEARCH BUTTONS
// ==========================================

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

// ==========================================
// INITIALIZE
// ==========================================

loadHotels();