import { act, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";
import { getCategories, getOffers, getProducts, getSections } from "./api";

jest.mock("./api", () => ({
  applyPromoCode: jest.fn(),
  checkout: jest.fn(),
  downloadInvoice: jest.fn(),
  getCategories: jest.fn(),
  getOffers: jest.fn(),
  getOrders: jest.fn(),
  getProducts: jest.fn(),
  getReviews: jest.fn(),
  getSections: jest.fn(),
  login: jest.fn(),
  logout: jest.fn(),
  register: jest.fn(),
  requestReturn: jest.fn(),
  submitReview: jest.fn(),
}));

beforeEach(() => {
  localStorage.clear();
  getCategories.mockResolvedValue([]);
  getProducts.mockResolvedValue([]);
  getSections.mockResolvedValue([]);
  getOffers.mockResolvedValue([]);
});

test("renders the storefront and loads its catalog", async () => {
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole("heading", { name: /silver, made/i })).toBeInTheDocument();
  expect(getProducts).toHaveBeenCalled();
  expect(screen.getByRole("heading", { name: /made for your moments/i })).toBeInTheDocument();
});

test("shows email registration fields", async () => {
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  fireEvent.click(screen.getByRole("button", { name: /create account/i }));
  expect(screen.getByLabelText(/your name/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/password/i)).toBeInTheDocument();
});
