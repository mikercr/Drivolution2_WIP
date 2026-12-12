using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace Drivolution.Models;

[Table("product_phase")]
public class ProductPhaseModel
{
    [Column("arrival_time")]
    public DateTime? ArrivalTime { get; set; }

    [Column("processing_start_time")]
    public DateTime? ProcessingStartTime { get; set; }

    [Column("processing_end_time")]
    public DateTime? ProcessingEndTime { get; set; }

    [Column("operation_id")]
    public string? OperationId { get; set; }

    [Column("execution_status")]
    public string? ExecutionStatus { get; set; }

    [Column("execution_support_id")]
    public int? ExecutionSupportId { get; set; }

    [Column("start_event_id")]
    public string? StartEventId { get; set; }

    [Column("end_event_id")]
    public string? EndEventId { get; set; }

    [Column("quality_floor")]
    public int? QualityFloor { get; set; }

    [Key]
    [Column("id")]
    public int Id { get; set; }

    [Column("notes")]
    public string? Notes { get; set; }

    [Column("result")]
    public string? Result { get; set; }

    [Column("datetime_ini")]
    [Required]
    public DateTime DatetimeIni { get; set; }

    [Column("datetime_end")]
    public DateTime? DatetimeEnd { get; set; }

    [Column("manufacturing_phase_id")]
    [Required]
    public int ManufacturingPhaseId { get; set; }

    [Column("product_id")]
    [Required]
    public int ProductId { get; set; }

    [Column("workstation_id")]
    [Required]
    public int WorkstationId { get; set; }

    [Column("quality_id")]
    public int? QualityId { get; set; }

    // Navigation
    [ForeignKey("ManufacturingPhaseId")]
    public ManufacturingPhaseModel ManufacturingPhase { get; set; } = null!;

    [ForeignKey("ProductId")]
    public ProductModel Product { get; set; } = null!;

    [ForeignKey("WorkstationId")]
    public WorkstationModel Workstation { get; set; } = null!;

    [ForeignKey("QualityId")]
    public QualityCheckModel? QualityCheck { get; set; }
    public ICollection<AlertModel> Alerts { get; set; } = new List<AlertModel>();
}
