
// SplitStay stay-option generator
// Uses real hotel and room-type IDs returned by the backend.
// Does not generate simulated prices or claim live availability.

function addDays(dateString, days) {
  const date = new Date(`${dateString}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}


function nightsBetween(checkIn, checkOut) {
  const start = new Date(`${checkIn}T00:00:00Z`);
  const end = new Date(`${checkOut}T00:00:00Z`);

  return Math.round((end - start) / 86400000);
}


function validId(value) {
  const id = Number(value);
  return Number.isInteger(id) && id > 0;
}


function activeRooms(rooms) {
  if (!Array.isArray(rooms)) {
    return [];
  }

  return rooms.filter((room) => {
    return (
      room &&
      room.active !== false &&
      validId(room.id) &&
      typeof room.name === "string" &&
      room.name.trim() !== ""
    );
  });
}


function roomsForHotel(roomTypesByHotel, hotelId) {
  return activeRooms(
    roomTypesByHotel[String(hotelId)] ||
    roomTypesByHotel[hotelId] ||
    [],
  );
}


function makePart(hotel, room, checkIn, checkOut) {
  return {
    hotel_id: Number(hotel.id),
    room_type_id: Number(room.id),
    hotel: hotel.name,
    room_type: room.name,
    check_in: checkIn,
    check_out: checkOut,
    nights: nightsBetween(checkIn, checkOut),
  };
}


function makeOption(kind, parts) {
  return {
    kind,
    parts,
  };
}


function validateSearch(search, hotels, roomTypesByHotel) {
  if (!search || typeof search !== "object") {
    throw new Error("Please enter your stay details.");
  }

  const hotelId = Number(search.hotel_id);
  const selectedHotel = hotels.find(
    (hotel) => Number(hotel.id) === hotelId,
  );

  if (!selectedHotel) {
    throw new Error("Please select a valid hotel.");
  }

  if (!search.check_in || !search.check_out) {
    throw new Error("Please select your check-in and check-out dates.");
  }

  const nights = nightsBetween(search.check_in, search.check_out);

  if (nights < 2) {
    throw new Error("SplitStay requires a stay of at least two nights.");
  }

  const guests = Number(search.guests);

  if (!Number.isInteger(guests) || guests < 1 || guests > 20) {
    throw new Error("Guest count must be between 1 and 20.");
  }

  const selectedRooms = roomsForHotel(
    roomTypesByHotel,
    selectedHotel.id,
  );

  if (selectedRooms.length === 0) {
    throw new Error(
      `No active room types were found for ${selectedHotel.name}.`,
    );
  }

  return {
    selectedHotel,
    selectedRooms,
    nights,
  };
}


export function searchStay(search, hotels, roomTypesByHotel) {
  if (!Array.isArray(hotels) || hotels.length === 0) {
    throw new Error("No hotels are currently available.");
  }

  const {
    selectedHotel,
    selectedRooms,
    nights,
  } = validateSearch(search, hotels, roomTypesByHotel);

  const options = [];

  // --------------------------------------------------
  // OPTION 1: One room type for the entire stay.
  // Generate one option for every active room type.
  // --------------------------------------------------

  for (const room of selectedRooms) {
    options.push(
      makeOption("full", [
        makePart(
          selectedHotel,
          room,
          search.check_in,
          search.check_out,
        ),
      ]),
    );
  }


  // --------------------------------------------------
  // OPTION 2: Change room type within the same hotel.
  // Split the stay into two consecutive date segments.
  // --------------------------------------------------

  if (selectedRooms.length >= 2) {
    const middleNights = Math.floor(nights / 2);
    const middleDate = addDays(search.check_in, middleNights);

    options.push(
      makeOption("same_hotel", [
        makePart(
          selectedHotel,
          selectedRooms[0],
          search.check_in,
          middleDate,
        ),
        makePart(
          selectedHotel,
          selectedRooms[1],
          middleDate,
          search.check_out,
        ),
      ]),
    );
  }


  // --------------------------------------------------
  // OPTION 3: Change hotels during the stay.
  // First segment: selected hotel.
  // Second segment: another active hotel.
  // --------------------------------------------------

  const middleNights = Math.floor(nights / 2);
  const middleDate = addDays(search.check_in, middleNights);

  const firstRoom = selectedRooms[0];

  for (const alternativeHotel of hotels) {
    if (Number(alternativeHotel.id) === Number(selectedHotel.id)) {
      continue;
    }

    if (!validId(alternativeHotel.id)) {
      continue;
    }

    const alternativeRooms = roomsForHotel(
      roomTypesByHotel,
      alternativeHotel.id,
    );

    for (const alternativeRoom of alternativeRooms) {
      options.push(
        makeOption("nearby_hotel", [
          makePart(
            selectedHotel,
            firstRoom,
            search.check_in,
            middleDate,
          ),
          makePart(
            alternativeHotel,
            alternativeRoom,
            middleDate,
            search.check_out,
          ),
        ]),
      );
    }
  }


  if (options.length === 0) {
    throw new Error("No stay options could be generated.");
  }

  return options;
}


// Retained for compatibility with any older demo code.
// This helper does not calculate or confirm a price.

export function createDemoRequest(data) {
  return {
    status: "PENDING_DEMO",
    guest_name: data.guest_name,
    guest_email: data.guest_email,
    parts: data.parts,
    total_usd: null,
    message: "Pricing and availability must be verified by the server.",
  };
}
