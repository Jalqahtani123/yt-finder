import { Navigate } from "react-router";
import { ReviewQueue } from "../components/ReviewQueue";
import { useEntityType, useSavedView } from "../hooks/useSavedView";

export default function Queue() {
  const saved = useSavedView("queue");
  const [type] = useEntityType();
  return saved ? <Navigate to={{ search: saved }} replace /> : <ReviewQueue key={type} type={type} />;
}
