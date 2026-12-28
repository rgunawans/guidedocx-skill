public class Invoice
{
    [Required]
    [Display(Name = "Invoice Number")]
    public string Number { get; set; }
    [Range(1, 100)]
    public decimal Total { get; set; }
}
