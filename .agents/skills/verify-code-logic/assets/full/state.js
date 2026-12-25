export function next(ready, paid) {
    if (!ready) return "pending";
    if (paid) return "sent";
    return "wait";
}
