namespace Drivolution.DTO;

public class WipItemDTO
{
    public DateTime? ArrivalTime { get; set; }
    public DateTime? ProcessingStartTime { get; set; }
    public DateTime? ProcessingEndTime { get; set; }
    public string? OperationId { get; set; }
    public string? ExecutionStatus { get; set; }
    public int ProductId { get; set; }
    public int ModelId { get; set; }
    public string? SerialNumber { get; set; }
    public int ProductionLineId { get; set; }
    public string? ProductionLineName { get; set; }
    public int WorkstationId { get; set; }
    public string? Workstation { get; set; }
    public string? CurrentPhase { get; set; }
    public int? EstimatedDuration { get; set; }
    public int? TimeThresholdPct { get; set; }
    public DateTime StartedAt { get; set; }
    public DateTime? EndedAt { get; set; }
    public string? Result { get; set; }
    public string? WipStatus { get; set; }
    public int ElapsedSeconds { get; set; }
    public int? PredictedPhaseDurationSeconds { get; set; }
    public bool PredictedPhaseDurationIsMl { get; set; }
}