// ==========================================
// SPLITSTAY - DEMO AVAILABILITY ENGINE
// Live hotel and room-type names.
// Simulated availability and pricing.
// ==========================================

function addDays(dateString, days) {
  const date = new Date(`${dateString}T12:00:00`);
  date.setDate(date.getDate() + days);

  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

function nightsBetween(checkIn, checkOut) {
  const start = new Date(`${checkIn}T12:00:00`);
  const end = new Date(`${checkOut}T12:00:00`);

  return Math.round((end - start) / 86400000);
}

function makePart(hotel, room, checkIn, checkOut, pricePerNight) {
  const nights = nightsBetween(checkIn, checkOut);

  return {
    hotel,
    room_type: room,
    check_in: checkIn,
    check_out: checkOut,
    nights,
    price_usd: nights * pricePerNight,
  };
}

function makeOption(kind, parts) {
  return {
    kind,
    parts,
    total_usd: parts.reduce(
      (total, part) => total + part.price_usd,
      0
    ),
  };
}

function findRoom(rooms, name, hotelName) {
  const room = rooms.find((item) => item.name === name);

  if (!room) {
    throw new Error(
      `${name} is not configured for ${hotelName}.`
    );
  }

  return room.name;
}

// ==========================================
// SEARCH AVAILABILITY
// ==========================================

export function searchStay(search, hotels, roomTypesByHotel) {
  const { hotel_id, check_in, check_out, guests } = search;

  const hotel = hotels.find(
    (item) => Number(item.id) === Number(hotel_id)
  );

  if (!hotel) {
    throw new Error("Please select a valid hotel.");
  }

  if (!check_in || !check_out) {
    throw new Error(
      "Please select your check-in and check-out dates."
    );
  }

  const nights = nightsBetween(check_in, check_out);

  if (nights < 2) {
    throw new Error("Please select at least two nights.");
  }

  if (guests < 1 || guests > 20) {
    throw new Error("Please enter a valid number of guests.");
  }

  const rooms = roomTypesByHotel[hotel_id] || [];

  if (rooms.length === 0) {
    throw new Error(
      `No room types are configured for ${hotel.name}.`
    );
  }

  const standardRoom = findRoom(
    rooms,
    "Standard Room",
    hotel.name
  );

  const deluxeRoom = findRoom(
    rooms,
    "Deluxe Room",
    hotel.name
  );

  const middleNights = Math.floor(nights / 2);
  const middleDate = addDays(check_in, middleNights);

  const options = [];

  // OPTION 1: ONE ROOM FOR THE ENTIRE STAY

  options.push(
    makeOption("full", [
      makePart(
        hotel.name,
        standardRoom,
        check_in,
        check_out,
        85
      ),
    ])
  );

  // OPTION 2: ROOM RELOCATION WITHIN THE SAME HOTEL

  options.push(
    makeOption("same_hotel", [
      makePart(
        hotel.name,
        standardRoom,
        check_in,
        middleDate,
        75
      ),

      makePart(
        hotel.name,
        deluxeRoom,
        middleDate,
        check_out,
        105
      ),
    ])
  );

  // OPTION 3: RELOCATION TO ANOTHER HOTEL

  const alternativeHotel = hotels.find(
    (item) => Number(item.id) !== Number(hotel_id)
  );

  if (alternativeHotel) {
    const alternativeRooms =
      roomTypesByHotel[alternativeHotel.id] || [];

    const seaViewRoom = findRoom(
      alternativeRooms,
      "Sea View Room",
      alternativeHotel.name
    );

    options.push(
      makeOption("nearby_hotel", [
        makePart(
          hotel.name,
          standardRoom,
          check_in,
          middleDate,
          75
        ),

        makePart(
          alternativeHotel.name,
          seaViewRoom,
          middleDate,
          check_out,
          115
        ),
      ])
    );
  }

  return options;
}

// ==========================================
// SIMULATED BOOKING REQUEST
// ==========================================

export function createDemoRequest(data) {
  if (!data.guest_name || !data.guest_email) {
    throw new Error("Please enter your name and email.");
  }

  if (!data.parts || !data.parts.length) {
    throw new Error("Please select a stay first.");
  }

  return {
    reference:
      "DEMO-" + Date.now().toString().slice(-8),

    status: "PENDING_DEMO",

    message:
      "Your demonstration request has been received. No actual booking has been made.",

    guest_name: data.guest_name,

    guest_email: data.guest_email,

    total_usd: data.parts.reduce(
      (sum, part) => sum + part.price_usd,
      0
    ),
  };
}