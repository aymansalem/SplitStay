import { element, api } from "./common.js";

const byId = (id) => document.getElementById(id);

const searchForm = byId("search");
const requestForm = byId("request");
const results = byId("results");
const message = byId("message");

let hotels = [];
let search = null;
let chosen = null;

const headings = {
  full: "One room for your whole stay",
  same_hotel: "Combined stay — same hotel",
  cross_hotel: "Combined stay — multiple hotels",
};

const ROOM_IMAGES = {
  "Standard Room": "./images/rooms/standard-room.jpg",
  "Double Room": "./images/rooms/double-room.jpg",
  "Deluxe Room": "./images/rooms/deluxe-room.jpg",
  "Sea View Room": "./images/rooms/sea-view-room.jpg",
  "General Rooms": "./images/rooms/room-placeholder.jpg",
  "Delux Rooms": "./images/rooms/room-placeholder.jpg",
  "Luxury Rooms": "./images/rooms/room-placeholder.jpg",
  "Family Room": "./images/rooms/room-placeholder.jpg",
  "Family Duplex Room": "./images/rooms/room-placeholder.jpg",
  "Superior Room": "./images/rooms/room-placeholder.jpg",
};


// LOAD HOTELS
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

    select.value = String(hotels[0].id);
    select.disabled = false;

    message.textContent = "";

  } catch (error) {
    select.replaceChildren(
      new Option("Hotels unavailable", "")
    );

    message.textContent =
      `Could not load hotels: ${error.message}`;

    message.className = "error";
  }
}


// RESET RESULTS
function reset() {
  results.replaceChildren();

  requestForm.hidden = true;

  message.textContent = "";
  message.className = "muted";

  chosen = null;
}


// DATE FORMATTING
function formatDate(value) {
  return new Date(`${value}T00:00:00`).toLocaleDateString(
    "en-GB",
    {
      weekday: "short",
      day: "numeric",
      month: "short",
      year: "numeric",
    }
  );
}


// PRICE FORMATTING
function formatPrice(value, currency) {
  const amount = Number(value);

  if (!Number.isFinite(amount)) {
    return `${currency} ${value}`;
  }

  return `${currency} ${amount.toFixed(2)}`;
}


// NORMALIZE API RESULT
function normalizeOption(option) {
  if (!Array.isArray(option.segments) || option.segments.length === 0) {
    throw new Error("The server returned an invalid stay itinerary.");
  }

  const parts = option.segments.map((segment) => ({
    hotel_id: Number(segment.hotel_id),
    room_type_id: Number(segment.room_type_id),
    hotel: segment.hotel_name,
    room_type: segment.room_type_name,
    check_in: segment.check_in,
    check_out: segment.check_out,
    nights: Number(segment.nights),
    price: segment.price,
  }));

  let kind = option.combination_type;

  if (parts.length === 1) {
    kind = "full";
  }

  return {
    kind,
    parts,
    total_price: option.total_price,
    currency: option.currency || "USD",
    segment_count: parts.length,
    nights: Number(option.nights),
  };
}


// DISPLAY A STAY SEGMENT
function stayPartRow(part, number) {
  const row = element("div", "", "part");
  const detail = element("div");

  detail.append(
    element(
      "strong",
      `${part.room_type}, ${part.hotel}`
    ),

    element(
      "p",
      `${formatDate(part.check_in)} → ${formatDate(part.check_out)} · ${part.nights} nights`,
      "muted"
    ),

    element(
      "p",
      `Segment price: ${formatPrice(
        part.price,
        chosen?.currency || search?.currency || "USD"
      )}`,
      "muted"
    )
  );

  row.append(
    element("span", String(number), "dot"),
    detail
  );

  return row;
}


// ROOM PHOTOGRAPHS
function roomImage(part) {
  const wrapper = element("div", "", "room-image-wrap");
  const image = document.createElement("img");

  image.className = "room-image";

  image.src =
    ROOM_IMAGES[part.room_type] ||
    "./images/rooms/room-placeholder.jpg";

  image.alt = `${part.room_type} at ${part.hotel}`;
  image.loading = "lazy";

  image.onerror = () => {
    image.remove();

    wrapper.classList.add("image-not-added");

    wrapper.textContent =
      `Photograph unavailable: ${part.room_type}`;
  };

  wrapper.append(image);

  return wrapper;
}


// AUTOMATICALLY SELECT THE BEST STAY
function choose(option) {
  chosen = option;

  byId("summary").replaceChildren(
    ...option.parts.map((part, index) =>
      stayPartRow(part, index + 1)
    )
  );

  const moves = option.parts.length > 1;

  byId("move-line").hidden = !moves;
  byId("move").required = moves;
  byId("move").checked = false;

  byId("request-error").textContent = "";

  requestForm.hidden = false;
}


// DISPLAY ONE COMBINED STAY
function optionCard(option) {
  const card = element("article", "", "card");

  card.append(
    element(
      "span",
      headings[option.kind] || "Your combined stay",
      "tag"
    )
  );

  option.parts.forEach((part, index) => {
    card.append(roomImage(part));
    card.append(stayPartRow(part, index + 1));
  });

  card.append(
    element(
      "p",
      `Total estimated price: ${formatPrice(
        option.total_price,
        option.currency
      )}`,
      "total"
    )
  );

  card.append(
    element(
      "p",
      "Availability and final pricing will be verified again when you submit your request.",
      "muted"
    )
  );

  return card;
}


// RUN LIVE SEARCH
async function runSearch() {
  reset();

  const hotelId = byId("hotel").value;
  const checkIn = byId("check-in").value;
  const checkOut = byId("check-out").value;
  const guests = Number(byId("guests").value);

  if (!hotelId) {
    message.textContent = "Please select a hotel.";
    message.className = "error";
    return;
  }

  if (!checkIn || !checkOut || checkOut <= checkIn) {
    message.textContent =
      "Please select valid check-in and check-out dates.";

    message.className = "error";
    return;
  }

  if (!Number.isInteger(guests) || guests < 1 || guests > 20) {
    message.textContent = "Please enter a valid number of guests.";
    message.className = "error";
    return;
  }

  search = {
    hotel_id: Number(hotelId),
    check_in: checkIn,
    check_out: checkOut,
    guests,
    adults: guests,
    children: 0,
    currency: "USD",
  };

  try {
    message.textContent =
      "Searching live hotel availability...";

    message.className = "muted";

    const params = new URLSearchParams({
      hotel_id: String(search.hotel_id),
      check_in: search.check_in,
      check_out: search.check_out,
      adults: String(search.adults),
      children: "0",
      max_segments: "2",
      max_options: "100",
    });

    const data = await api(
      `/search-stays?${params.toString()}`
    );

    if (!Array.isArray(data.options)) {
      throw new Error(
        "The availability server returned an invalid search result."
      );
    }

    if (data.options.length === 0) {
      message.textContent =
        "No complete stay could be created for the selected dates.";

      message.className = "muted";
      return;
    }

    // Convert API results into frontend objects.
    const options = data.options.map(normalizeOption);

    // Backend ranking determines the preferred result:
    // 1. One room for the entire stay.
    // 2. Multiple rooms in the same hotel.
    // 3. Multiple hotels.
    // 4. Lowest price within the ranking.

    const bestStay = options[0];

    search.currency = bestStay.currency;

    // Automatically select the best complete itinerary.
    choose(bestStay);

    // Display ONLY that itinerary.
    results.replaceChildren(
      optionCard(bestStay)
    );

    message.textContent =
      "Your complete combined stay is ready. " +
      "Availability and pricing will be verified again when you submit your request.";

    message.className = "muted";

  } catch (error) {
    message.textContent = error.message;
    message.className = "error";
  }
}


// HOTEL SELECTION
byId("hotel").addEventListener("change", () => {
  reset();
});


// MAIN SEARCH
searchForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  await runSearch();
});


// SUBMIT GUEST REQUEST
requestForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const button = requestForm.querySelector(
    'button[type="submit"]'
  );

  button.disabled = true;

  try {
    if (!chosen) {
      throw new Error(
        "Please search for a stay before submitting your request."
      );
    }

    if (
      chosen.parts.length > 1 &&
      !byId("move").checked
    ) {
      throw new Error(
        "Please accept changing room or hotel during your stay."
      );
    }

    const requestData = {
      search: {
        hotel_id: search.hotel_id,
        check_in: search.check_in,
        check_out: search.check_out,
        guests: search.guests,
        adults: search.adults,
        children: search.children,
      },

      parts: chosen.parts.map((part) => ({
        hotel_id: part.hotel_id,
        room_type_id: part.room_type_id,
        hotel: part.hotel,
        room_type: part.room_type,
        check_in: part.check_in,
        check_out: part.check_out,
        nights: part.nights,
      })),

    guest_first_name: byId("first-name").value.trim(),
guest_last_name: byId("last-name").value.trim(),
guest_email: byId("email").value.trim(),
guest_phone: byId("phone").value.trim(),
    };

    const response = await api(
      "/guest-requests",
      requestData
    );

    const reference = response.request.reference;
    const total = response.estimated_total;
    const currency = response.currency || chosen.currency;

    reset();
    requestForm.reset();

    message.textContent =
      `${response.message} Reference: ${reference}. ` +
      `Estimated total: ${formatPrice(total, currency)}. ` +
      "Your request is pending. No hotel booking has been confirmed.";

    message.className = "card";

    message.scrollIntoView({
      behavior: "smooth",
    });

  } catch (error) {
    byId("request-error").textContent = error.message;

  } finally {
    button.disabled = false;
  }
});


// RESET RESULTS WHEN SEARCH INPUT CHANGES
searchForm.addEventListener("input", () => {
  reset();
});


// INITIALIZE
loadHotels();