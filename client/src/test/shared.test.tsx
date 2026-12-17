import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it } from "vitest";
import { useAuth } from "@/shared/auth/authStore";
import { RequireRole } from "@/shared/auth/RequireRole";
import { formatDuration, formatVnd, formatVndShort, normalizeVi } from "@/shared/format";
import {
  AUDIT_ACTION_LABEL,
  ERROR_MESSAGE,
  errorMessage,
  ITEM_STATUS_LABEL,
  TABLE_STATUS_LABEL,
} from "@/shared/labels";
import { NumericKeypad, suggestCashAmounts } from "@/shared/ui/NumericKeypad";
import { TableTile } from "@/shared/ui/TableTile";

describe("Định dạng Việt Nam", () => {
  it("định dạng tiền VND số nguyên", () => {
    expect(formatVnd(1649470)).toBe("1.649.470 ₫");
    expect(formatVnd("159220", false)).toBe("159.220");
    expect(formatVndShort(2_180_000)).toBe("2,18tr");
    expect(formatVndShort(245_000)).toBe("245k");
  });
  it("thời lượng & tìm không dấu", () => {
    expect(formatDuration(9)).toBe("9p");
    expect(formatDuration(65)).toBe("1g05");
    expect(normalizeVi("Đậu phụ tẩm hành")).toBe("dau phu tam hanh");
  });
});

describe("Quy tắc ngôn ngữ giao diện", () => {
  it("đủ nhãn cho 5 trạng thái bàn, 6 trạng thái món, 14 loại nhật ký", () => {
    expect(Object.keys(TABLE_STATUS_LABEL)).toHaveLength(5);
    expect(Object.keys(ITEM_STATUS_LABEL)).toHaveLength(6);
    expect(Object.keys(AUDIT_ACTION_LABEL)).toHaveLength(14);
  });
  it("không nhãn nào chứa mã kỹ thuật", () => {
    const all = [
      ...Object.values(TABLE_STATUS_LABEL),
      ...Object.values(ITEM_STATUS_LABEL),
      ...Object.values(AUDIT_ACTION_LABEL),
      ...Object.values(ERROR_MESSAGE),
    ];
    for (const text of all) expect(text).not.toMatch(/UC-\d|NFR-|ERR_|Idempot|ACID|WebSocket|[A-Z]{3,}_[A-Z]/);
  });
  it("mã lỗi lạ dùng câu dự phòng", () => {
    expect(errorMessage("ERR_ITEM_ALREADY_PREPARING")).toContain("Báo sự cố");
    expect(errorMessage("ERR_KHONG_CO", "Câu từ server")).toBe("Câu từ server");
  });
});

describe("Thành phần dùng chung", () => {
  it("ô bàn luôn có nhãn chữ kèm màu", () => {
    render(<TableTile tableNumber="A05" status="CHO_THANH_TOAN" detail="2,18tr" />);
    expect(screen.getByRole("button", { name: /Bàn A05 — Chờ thanh toán/ })).toBeInTheDocument();
    expect(screen.getByText("Chờ thanh toán")).toBeInTheDocument();
  });

  it("bàn phím số nhập tiền & gợi ý mệnh giá", async () => {
    function Harness() {
      const [v, setV] = useState("");
      return (
        <>
          <NumericKeypad value={v} onChange={setV} />
          <output data-testid="v">{v}</output>
        </>
      );
    }
    render(<Harness />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "2" }));
    await user.click(screen.getByRole("button", { name: "000" }));
    await user.click(screen.getByRole("button", { name: "000" }));
    expect(screen.getByTestId("v")).toHaveTextContent("2000000");
    await user.click(screen.getByRole("button", { name: "Xóa 1 số" }));
    expect(screen.getByTestId("v")).toHaveTextContent("200000");
    const s = suggestCashAmounts(1_649_470);
    expect(s[0]).toEqual({ label: "Đủ tiền", amount: 1_649_470 });
    expect(s.map((x) => x.amount)).toEqual([1_649_470, 1_650_000, 1_700_000, 2_000_000]);
  });
});

describe("Chặn tuyến theo vai trò", () => {
  beforeEach(() => useAuth.getState().clear());

  const renderAt = (path: string) => {
    const router = createMemoryRouter(
      [
        { path: "/login", element: <p>Trang đăng nhập</p> },
        { path: "/waiter/tables", element: <p>Màn hình chạy bàn</p> },
        { path: "/manager/live", element: <RequireRole roles={["MANAGER"]}><p>Màn hình quản lý</p></RequireRole> },
      ],
      { initialEntries: [path] },
    );
    render(<RouterProvider router={router} />);
  };

  it("chưa đăng nhập ⇒ về trang đăng nhập", async () => {
    renderAt("/manager/live");
    expect(await screen.findByText("Trang đăng nhập")).toBeInTheDocument();
  });

  it("sai vai trò ⇒ về màn hình mặc định của mình", async () => {
    useAuth.getState().setSession("t", {
      employee_id: 6, full_name: "Lan", role_id: "WAITER", default_screen: "/waiter/tables",
    });
    renderAt("/manager/live");
    expect(await screen.findByText("Màn hình chạy bàn")).toBeInTheDocument();
  });

  it("đúng vai trò ⇒ vào được", async () => {
    useAuth.getState().setSession("t", {
      employee_id: 1, full_name: "Nam", role_id: "MANAGER", default_screen: "/manager/live",
    });
    renderAt("/manager/live");
    expect(await screen.findByText("Màn hình quản lý")).toBeInTheDocument();
  });
});
