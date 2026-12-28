using HgssSave.Core;
using PKHeX.Core;

namespace HgssSave.PKHeX;

/// <summary>Only the regions in docs/timeline.md may cross from a checkpoint into a base.</summary>
public sealed class TimelineSave
{
    private readonly SaveFile save;
    private readonly byte[] original;
    private readonly IEventFlag37 events;
    public string Game => save.Version.ToString();
    public int PartyCount => save.PartyCount;
    public string Hash => HashUtil.Sha256(original);

    public TimelineSave(byte[] bytes)
    {
        original = bytes.ToArray();
        if (bytes.Length != 0x80000)
            throw HgssException.UnsupportedSave("timeline-size", "Expected a raw 512 KiB save.");
        save = SaveUtil.GetSaveFile(bytes.ToArray()) switch
        {
            SAV4Pt pt => pt,
            SAV5BW bw when bw.Version is GameVersion.B or GameVersion.W => bw,
            _ => throw HgssException.UnsupportedSave("timeline-game", "Expected Platinum, Black or White (original games)."),
        };
        if (!save.ChecksumsValid)
            throw HgssException.Structural("timeline-checksum", save.ChecksumInfo);
        events = save is SAV4Pt p ? p : ((SAV5BW)save).EventWork;
    }

    private Span<byte> Data => save is SAV4Pt pt ? pt.General : save.Data;
    // PKHeX SAV4Pt, PlayerBag4Pt, SaveBlockAccessor5BW and pret's save_table.c.
    private static (string Name, int Offset, int Length)[] Regions(string game) => game == "Pt"
        ? [("progress", 0x85, 1), ("dexUnlocks", 0x1640, 4), ("bag", 0x630, 0x774), ("poketch", 0x1160, 35), ("field", 0x1280, 0xA0), ("objects", 0x2858, 64 * 0x50)]
        : [("bag", 0x18400, 0x9C0), ("field", 0x19500, 0x9C), ("objects", 0x1E200, 0x1400),
           ("gymTeams", 0x21258, 0x60), ("boulders", 0x21000, 0x168), ("gimmick", 0x20900, 0x94)];

    public static void Validate(StoryState state)
    {
        if (state is null || state.Flags is null || state.Work is null || state.Regions is null ||
            state.Game is not ("Pt" or "B" or "W") || state.Badges is < 0 or > 255 ||
            state.Work.Length != (state.Game == "Pt" ? 288 : 318) ||
            state.Flags.Any(f => f is < 0 or >= 2912) || !state.Flags.SequenceEqual(state.Flags.Distinct().Order()))
            throw HgssException.BadArguments("timeline-state", "Invalid game, badges, flags, work count or regions.");
        var regions = Regions(state.Game);
        if (state.Regions.Count != regions.Length ||
            regions.Any(r => !state.Regions.TryGetValue(r.Name, out var data) || data is null || data.Length != r.Length))
            throw HgssException.BadArguments("timeline-state", "Invalid game, badges, flags, work count or regions.");
    }

    public void RequireLaterThan(TimelineSave prior)
    {
        static int Time(SaveFile s) => (s.PlayedHours * 60 + s.PlayedMinutes) * 60 + s.PlayedSeconds;
        var priorBadges = prior.Read().Badges;
        if (Game != prior.Game || save.ID32 != prior.save.ID32 || save.OT != prior.save.OT ||
            save.Language != prior.save.Language || Time(save) <= Time(prior.save) ||
            (Read().Badges & priorBadges) != priorBadges)
            throw HgssException.Precondition("timeline-lineage",
                "Expected the same game, trainer and language, increasing play time and no lost badges.");
    }

    public StoryState Read()
    {
        var regions = new Dictionary<string, byte[]>();
        foreach (var (name, offset, length) in Regions(Game))
            regions.Add(name, Data.Slice(offset, length).ToArray());
        int badges = save is SAV4Pt pt ? pt.Badges : ((SAV5BW)save).Misc.Badges;
        return new(Game, badges, Enumerable.Range(0, events.EventFlagCount).Where(events.GetEventFlag).ToArray(),
            Enumerable.Range(0, events.EventWorkCount).Select(events.GetWork).ToArray(), regions);
    }

    private void Apply(StoryState state)
    {
        if (state.Game != Game)
            throw HgssException.Precondition("timeline-version", $"Cannot apply {state.Game} to {Game}.");
        Validate(state);
        if (save is SAV4Pt pt) pt.Badges = (byte)state.Badges;
        else ((SAV5BW)save).Misc.Badges = state.Badges;
        var flags = state.Flags.ToHashSet();
        for (int i = 0; i < events.EventFlagCount; i++) events.SetEventFlag(i, flags.Contains(i));
        for (int i = 0; i < events.EventWorkCount; i++) events.SetWork(i, state.Work[i]);
        foreach (var (name, offset, length) in Regions(Game))
            state.Regions[name].CopyTo(Data.Slice(offset, length));
    }

    public byte[] Export(StoryState target)
    {
        var before = Read();
        var baseline = new TimelineSave(original).save.Write().ToArray();
        Apply(target);
        var result = save.Write().ToArray();
        var reopened = new TimelineSave(result);
        if (!target.Matches(reopened.Read()))
            throw HgssException.Structural("timeline-readback", "Exported story state differs from plan.");
        // Undo only the modeled fields on the exported image and regenerate CRCs.
        // Any remaining difference from an unedited export is outside the transaction.
        reopened.Apply(before);
        if (!reopened.save.Write().Span.SequenceEqual(baseline))
            throw HgssException.Structural("timeline-audit", "Unexpected bytes outside the story state.");
        return result;
    }
}
