import moment from "moment";

function formatDate(d) {
  const options = {
    year: "numeric",
    month: "short",
    day: "numeric",
  };
  const date = moment(d).toDate();
  return `${date.toLocaleDateString(undefined, options)} ${date.toLocaleTimeString()}`;
}

export { formatDate };
