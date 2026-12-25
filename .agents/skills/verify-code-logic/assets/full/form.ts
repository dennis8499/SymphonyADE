export function allow(value: string): boolean {
    if (value.length > 50) return false;
    return true;
}
