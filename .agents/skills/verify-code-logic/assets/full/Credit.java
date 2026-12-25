public class Credit {
    public static int credit(boolean member, boolean valid) {
        int result = 0;
        if (member) result += 2;
        if (valid) result += 3;
        return result;
    }
}
