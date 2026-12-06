import { redirect } from "next/navigation";
import { financedSalesPath } from "@/lib/api";

export default function PreviousCashPage() {
  redirect(financedSalesPath);
}
