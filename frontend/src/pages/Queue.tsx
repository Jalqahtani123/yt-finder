import { ReviewQueue } from "../components/ReviewQueue";
import { useEntityType } from "../lib/entities";

export default function Queue() {
  const [type] = useEntityType();
  return <ReviewQueue key={type} type={type} />;
}
