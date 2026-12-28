using System.Buffers.Binary;

namespace HgssSave.Core;

public sealed record Sinnoh(string Commit, GymVictory[] Gyms, Dictionary<string, MapWarps> Warps);
public sealed record MapWarps(int Map, int[][] Points);

public sealed record GymVictory(string Leader, int Badge, int Map, int[] Set, int[] Clear,
    Dictionary<int, ushort> Work, ushort Tm, int Received)
{
    // Persistent victory branch only. Battle, score, journal and map scripts are separate systems.
    public StoryState Win(StoryState source)
    {
        if (source.Game != "Pt" || source.Position().Map != Map)
            throw HgssException.Precondition("gym-map", $"Expected {Leader}'s Platinum gym (map {Map}).");
        if ((source.Badges & (1 << Badge)) != 0 || source.Flags.Contains(Received))
            throw HgssException.Precondition("gym-complete", $"{Leader}'s badge or TM was already awarded.");

        var flags = source.Flags.ToHashSet();
        flags.UnionWith(Set);
        flags.ExceptWith(Clear);
        var work = source.Work.ToArray();
        foreach (var (index, value) in Work) work[index] = value;
        var bag = source.Regions["bag"].ToArray();
        if (TryAwardTm(bag.AsSpan(0x35C, 100 * 4))) flags.Add(Received);
        return source with
        {
            Badges = source.Badges | (1 << Badge), Flags = flags.Order().ToArray(), Work = work,
            Regions = new(source.Regions) { ["bag"] = bag },
        };
    }

    // pokeplatinum src/bag.c Pocket_FindSlotToAddItem, Bag_TryAddItem and Pocket_Sort.
    private bool TryAwardTm(Span<byte> pocket)
    {
        var slots = new (ushort Item, ushort Count)[100];
        for (var i = 0; i < slots.Length; i++)
            slots[i] = (BinaryPrimitives.ReadUInt16LittleEndian(pocket[(i * 4)..]),
                BinaryPrimitives.ReadUInt16LittleEndian(pocket[(i * 4 + 2)..]));
        var index = Array.FindIndex(slots, s => s.Item == Tm);
        if (index < 0) index = Array.FindIndex(slots, s => s == (0, 0));
        if (index < 0 || slots[index].Count >= 99) return false;
        slots[index] = (Tm, (ushort)(slots[index].Count + 1));
        int offset = 0;
        foreach (var (item, count) in slots.OrderBy(s => s.Count == 0).ThenBy(s => s.Item))
        {
            BinaryPrimitives.WriteUInt16LittleEndian(pocket[offset..], item);
            BinaryPrimitives.WriteUInt16LittleEndian(pocket[(offset + 2)..], count);
            offset += 4;
        }
        return true;
    }
}
