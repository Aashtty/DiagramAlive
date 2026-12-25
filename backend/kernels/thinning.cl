inline uint foreground(__global const uchar *image, int x, int y,
                       int width, int height) {
    if (x < 0 || x >= width || y < 0 || y >= height) {
        return 0;
    }
    return image[y * width + x];
}

__kernel void thin_step(__global const uchar *source,
                        __global uchar *target,
                        volatile __global uint *changed,
                        int width, int height, int step) {
    int x = get_global_id(0);
    int y = get_global_id(1);
    int index = y * width + x;
    if (!source[index]) {
        target[index] = 0;
        return;
    }

    uint north     = foreground(source, x,     y - 1, width, height);
    uint northeast = foreground(source, x + 1, y - 1, width, height);
    uint east      = foreground(source, x + 1, y,     width, height);
    uint southeast = foreground(source, x + 1, y + 1, width, height);
    uint south     = foreground(source, x,     y + 1, width, height);
    uint southwest = foreground(source, x - 1, y + 1, width, height);
    uint west      = foreground(source, x - 1, y,     width, height);
    uint northwest = foreground(source, x - 1, y - 1, width, height);

    uint count = north + northeast + east + southeast + south + southwest + west + northwest;
    uint transitions = (!north && northeast) + (!northeast && east)
                     + (!east && southeast) + (!southeast && south)
                     + (!south && southwest) + (!southwest && west)
                     + (!west && northwest) + (!northwest && north);
    bool removable = step == 0
        ? !(north * east * south) && !(east * south * west)
        : !(north * east * west) && !(north * south * west);

    if (count >= 2 && count <= 6 && transitions == 1 && removable) {
        target[index] = 0;
        atomic_or(changed, 1u);
    } else {
        target[index] = 1;
    }
}
