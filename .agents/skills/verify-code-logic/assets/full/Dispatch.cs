public class Dispatch {
    private static int Rate(int units) {
        if (units < 1) return 0;
        return 2;
    }

    public static int Charge(int units) {
        return Rate(units) * units;
    }
}
