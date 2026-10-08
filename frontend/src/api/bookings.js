import { apiClient } from "./client";

// Mirrors API_Specification_V1.md §10.
export async function createBooking(payload) {
  const { data } = await apiClient.post("/bookings", payload);
  return data;
}

// A person books a unit for a deal closed outside the system; the deal skips straight to Booked.
export async function bookManually(payload) {
  const { data } = await apiClient.post("/bookings/manual", payload);
  return data;
}

export async function listBookings({ dealId, leadId } = {}) {
  const { data } = await apiClient.get("/bookings", { params: { deal_id: dealId, lead_id: leadId } });
  return data;
}

export async function getBooking(bookingId) {
  const { data } = await apiClient.get(`/bookings/${bookingId}`);
  return data;
}

export async function confirmDispatch(bookingId, confirmedBy) {
  const { data } = await apiClient.post(`/bookings/${bookingId}/confirm-dispatch`, { confirmed_by: confirmedBy });
  return data;
}

export async function getPaymentSchedule(bookingId) {
  const { data } = await apiClient.get(`/bookings/${bookingId}/payment-schedule`);
  return data;
}

export async function recordPayment(bookingId, installmentId, { paidAmount, receiptRef } = {}) {
  const { data } = await apiClient.patch(`/bookings/${bookingId}/payments/${installmentId}`, {
    paid_amount: paidAmount, receipt_ref: receiptRef,
  });
  return data;
}

// The booking the agent is arranging for a lead (form sent → submitted → confirmed).
export async function listBookingRequests(leadId) {
  const { data } = await apiClient.get("/bookings/requests", { params: { lead_id: leadId } });
  return data;
}

// Send (or re-send) the booking form now — the manual twin of the autonomous step.
export async function sendBookingForm(leadId) {
  const { data } = await apiClient.post("/bookings/requests/send-form", { lead_id: leadId });
  return data;
}

// A person confirms the booking: it is created, the booking-amount payment is verified,
// and the confirmation + schedule are sent to the lead automatically.
export async function confirmBookingRequest(requestId, confirmedBy = "Manual") {
  const { data } = await apiClient.post(`/bookings/requests/${requestId}/confirm`, { confirmed_by: confirmedBy });
  return data;
}

export async function cancelBookingRequest(requestId, confirmedBy = "Manual") {
  const { data } = await apiClient.post(`/bookings/requests/${requestId}/cancel`, { confirmed_by: confirmedBy });
  return data;
}
