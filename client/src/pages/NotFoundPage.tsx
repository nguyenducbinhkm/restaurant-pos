import { Link } from "react-router";
import { Button } from "@/shared/ui/button";

export function NotFoundPage() {
  return (
    <main className="flex min-h-full flex-col items-center justify-center gap-4 p-6 text-center">
      <h1 className="text-2xl font-bold">Không tìm thấy trang</h1>
      <p className="text-muted">Đường dẫn không tồn tại hoặc đã thay đổi.</p>
      <Button asChild>
        <Link to="/">Về màn hình chính</Link>
      </Button>
    </main>
  );
}
