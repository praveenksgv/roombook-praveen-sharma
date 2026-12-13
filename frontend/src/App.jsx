import { useState } from "react";
import DateNav from "./components/DateNav.jsx";
import RoomList from "./components/RoomList.jsx";
import BookingList from "./components/BookingList.jsx";
import FindSlotForm from "./components/FindSlotForm.jsx";

const FIRST_SEEDED_DAY = "2026-12-07";

export default function App() {
  const [date, setDate] = useState(FIRST_SEEDED_DAY);
  const [bookingVersion, setBookingVersion] = useState(0);

  return (
    <main>
      <header>
        <h1>RoomBook</h1>
        <DateNav date={date} onChange={setDate} />
      </header>
      <FindSlotForm date={date} onBooked={() => setBookingVersion((version) => version + 1)} />
      <div className="layout">
        <RoomList />
        <BookingList key={`${date}-${bookingVersion}`} date={date} />
      </div>
    </main>
  );
}
