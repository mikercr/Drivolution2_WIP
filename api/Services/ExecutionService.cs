using System.Text.Json;
using Drivolution.Data;
using Drivolution.Models;
using Drivolution.Models.Constants;
using Drivolution.Services.Interface;
using Microsoft.EntityFrameworkCore;

namespace Drivolution.Services;

// One transaction per observation. Serialise updates to the same order before reading order progress.
public sealed class ExecutionService(ApplicationDbContext db, IProductPhaseService phases,
    ILocalizationHistoryService locations)
{
    public static string Mode => Environment.GetEnvironmentVariable("WIP_MODE") ?? "RFID_START_END";

    private async Task<ProductModel> Lock(int product)
    {
        db.ChangeTracker.Clear();
        var order = await db.Products.Where(p => p.Id == product)
            .Select(p => p.ManufacturingOrderId).SingleAsync();
        await db.Database.ExecuteSqlInterpolatedAsync($"SELECT pg_advisory_xact_lock(8041, {order})");
        return await db.Products.Include(p => p.ManufacturingOrder)
            .SingleAsync(p => p.Id == product);
    }

    private Task<ProductPhaseModel?> Open(int id) => db.ProductPhases
        .SingleOrDefaultAsync(p => p.ProductId == id && p.DatetimeEnd == null);

    private async Task<bool> Passed(ProductPhaseModel p)
    {
        var qc = await db.QualityChecks.Where(q => q.ProductId == p.ProductId &&
            q.ManufacturingPhaseId == p.ManufacturingPhaseId && q.Id > (p.QualityFloor ?? 0))
            .OrderByDescending(q => q.Id).FirstOrDefaultAsync();
        if (qc?.Status != QualityStatus.Passed) return false;
        p.QualityId = qc.Id;
        p.Result = qc.Status;
        return true;
    }

    private async Task FinishIfReady(ProductModel product, ProductPhaseModel visit)
    {
        if (visit.ProcessingEndTime == null || !await Passed(visit)) return;
        var route = await db.PhaseSequences.Where(r => r.ModelId == product.ModelId)
            .Select(r => r.ManufacturingPhaseId).ToListAsync();
        var done = await db.ProductPhases.Where(p => p.ProductId == product.Id &&
            p.ProcessingEndTime != null && p.Result == QualityStatus.Passed)
            .Select(p => p.ManufacturingPhaseId).ToListAsync();
        done.Add(visit.ManufacturingPhaseId);
        if (route.Count > 0 && !route.Except(done).Any() && !done.Except(route).Any())
        {
            visit.DatetimeEnd = visit.ProcessingEndTime;
            visit.ExecutionStatus = "RouteCompleted";
        }
        await db.SaveChangesAsync();
        if (visit.DatetimeEnd != null) await phases.UpdateMoStatus(product.Id);
    }

    public async Task<QualityCheckModel> Check(QualityCheckModel check)
    {
        await using var tx = await db.Database.BeginTransactionAsync();
        var product = await Lock(check.ProductId);
        var visit = await Open(product.Id);
        if (visit == null || visit.ManufacturingPhaseId != check.ManufacturingPhaseId)
            throw new InvalidOperationException("No matching open visit.");
        db.QualityChecks.Add(check);
        visit.Result = check.Status;
        await db.SaveChangesAsync();
        visit.QualityId = check.Id;
        await FinishIfReady(product, visit);
        await db.SaveChangesAsync();
        await tx.CommitAsync();
        return check;
    }

    public async Task<ProductPhaseModel?> Arrive(int pid, int support, int station, int phase)
    {
        await using var tx = await db.Database.BeginTransactionAsync();
        var product = await Lock(pid);
        if (product.ManufacturingOrder.Status is OrderStatus.Completed or OrderStatus.Cancelled)
            return null;
        if (!await db.SupportedProducts.AnyAsync(a => a.SupportId == support &&
            a.ProductId == pid && a.DatetimeEnd == null))
            throw new InvalidOperationException("Assignment changed.");
        if (await db.ProductPhases.AnyAsync(p => p.ProductId == pid && p.ExecutionStatus == "RouteCompleted"))
            return null;
        var previous = await Open(pid);
        if (previous?.WorkstationId == station && previous.ExecutionSupportId == support) return null;
        var now = DateTime.UtcNow;
        if (previous?.ProcessingEndTime > now)
            throw new InvalidOperationException("The workstation completion is in the future.");
        if (previous != null)
        {
            var canMove = previous.ProcessingEndTime != null ||
                (Mode == "RFID_START" && previous.ProcessingStartTime != null);
            if (!canMove || !await Passed(previous))
            {
                if (!await db.Alerts.AnyAsync(a => a.ProductPhaseId == previous.Id &&
                    a.Type == "execution_conflict" && a.Status == "open"))
                {
                    db.Alerts.Add(new AlertModel { ProductId = pid, ProductPhaseId = previous.Id,
                        Type = "execution_conflict", ProductSerial = product.SerialNumber ?? pid.ToString(),
                        PhaseName = previous.ManufacturingPhaseId.ToString(), TriggeredAt = now,
                        Notes = $"Observation at {station} before completion or quality release" });
                    await db.SaveChangesAsync();
                }
                await tx.CommitAsync();
                throw new InvalidOperationException("Previous operation or quality check incomplete.");
            }
            previous.DatetimeEnd = previous.ProcessingEndTime ?? now;
            if (previous.ProcessingEndTime == null) previous.ExecutionStatus = "EndInferred";
            await db.SaveChangesAsync();
        }
        await locations.Create(new DTO.CreateLocalizationHistoryDTO(support, station));
        var visit = new ProductPhaseModel {
            ProductId = pid, WorkstationId = station, ManufacturingPhaseId = phase,
            ArrivalTime = now, DatetimeIni = now, ExecutionStatus = "AwaitingProcessing",
            ExecutionSupportId = support,
            QualityFloor = await db.QualityChecks.Where(q => q.ProductId == pid)
                .MaxAsync(q => (int?)q.Id) ?? 0
        };
        db.ProductPhases.Add(visit);
        await db.SaveChangesAsync();
        await phases.UpdateMoStatus(pid);
        await tx.CommitAsync();
        return visit;
    }

    public async Task Receive(JsonElement entity)
    {
        string Read(string name)
        {
            if (!entity.TryGetProperty(name, out var value)) throw new InvalidOperationException(name);
            if (value.ValueKind == JsonValueKind.Object && !value.TryGetProperty("value", out value))
                throw new InvalidOperationException(name);
            var s = value.ToString();
            if (string.IsNullOrWhiteSpace(s) || s.Length > 128) throw new InvalidOperationException(name);
            return s;
        }
        var kind = Read("eventType");
        var op = Read("operationId");
        var eventId = Read("eventId");
        var stamp = Read("eventTimestamp");
        if (Mode == "RFID_ONLY" || kind is not ("ProcessingStarted" or "ProcessingCompleted") ||
            (kind == "ProcessingCompleted" && Mode == "RFID_START") ||
            !int.TryParse(Read("skidId"), out var skid) || !int.TryParse(Read("workstationId"), out var station) ||
            !stamp.EndsWith('Z') || !DateTimeOffset.TryParse(stamp, out var time))
            throw new InvalidOperationException("Invalid workstation event.");
        var when = time.UtcDateTime;
        await using var tx = await db.Database.BeginTransactionAsync();
        var pid = await db.SupportedProducts.Where(a => a.SupportId == skid && a.DatetimeEnd == null)
            .Select(a => a.ProductId).SingleAsync() ?? throw new InvalidOperationException("Unassigned skid.");
        var product = await Lock(pid);
        if (!await db.SupportedProducts.AnyAsync(a => a.SupportId == skid && a.ProductId == pid && a.DatetimeEnd == null))
            throw new InvalidOperationException("Assignment changed.");
        var prior = await db.ProductPhases.SingleOrDefaultAsync(p => p.StartEventId == eventId || p.EndEventId == eventId);
        if (prior != null)
        {
            if (prior.ProductId == pid && prior.ExecutionSupportId == skid && prior.WorkstationId == station &&
                prior.OperationId == op &&
                (kind == "ProcessingStarted" ? prior.ProcessingStartTime : prior.ProcessingEndTime) == when.AddTicks(-(when.Ticks % 10)) && (kind == "ProcessingStarted" ? prior.StartEventId : prior.EndEventId) == eventId)
                return;
            throw new InvalidOperationException("Conflicting event ID.");
        }
        var p = await Open(pid);
        if (p == null || p.WorkstationId != station || p.ExecutionSupportId != skid ||
            p.ArrivalTime == null || when < p.ArrivalTime || product.ManufacturingOrder.Status == OrderStatus.Cancelled)
            throw new InvalidOperationException("Unmatched workstation event.");
        if (kind == "ProcessingStarted")
        {
            if (p.ExecutionStatus != "AwaitingProcessing" || await db.ProductPhases.AnyAsync(x => x.OperationId == op))
                throw new InvalidOperationException("Invalid start.");
            p.OperationId = op;
            p.StartEventId = eventId;
            p.ProcessingStartTime = when;
            p.ExecutionStatus = "Processing";
        }
        else
        {
            if (p.ExecutionStatus != "Processing" || p.OperationId != op || when < p.ProcessingStartTime)
                throw new InvalidOperationException("Invalid completion.");
            p.EndEventId = eventId;
            p.ProcessingEndTime = when;
            p.ExecutionStatus = "ProcessingCompleted";
            await FinishIfReady(product, p);
        }
        await db.SaveChangesAsync();
        await tx.CommitAsync();
    }
}
